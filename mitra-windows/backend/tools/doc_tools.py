"""File & Document Power Tools: .txt, .md, .csv, .json, .docx, .pdf, .zip."""
from __future__ import annotations

import csv
import ctypes
import ctypes.wintypes as wintypes
import io
import json
import os
import zipfile
from pathlib import Path
from typing import Any

from ..core import MitraProblem, clean
from ..security_engine import validate_filesystem_path
from ..store import Store

TEXT_EXTS = {".txt", ".md", ".csv", ".json", ".py", ".js", ".ts", ".html", ".css", ".java", ".swift", ".ps1"}


def resolve_user_path(raw_path: str, allowed_root: Path | None = None, must_exist: bool = False) -> tuple[Path, bool]:
    """Resolve a path via centralized MITRA 7 security validation (handles junctions, traversal, system dirs)."""
    roots = [Path.home().resolve()]
    if allowed_root is not None:
        roots.insert(0, allowed_root.resolve())
    resolved, inside, _perm = validate_filesystem_path(raw_path, allowed_roots=roots, must_exist=must_exist)
    return resolved, inside


def read_document(raw_path: str, allowed_root: Path | None = None, max_chars: int = 12000) -> str:
    path, _ = resolve_user_path(raw_path, allowed_root, must_exist=True)
    if not path.is_file():
        raise MitraProblem(f"Not a file: {path}")
    ext = path.suffix.lower()
    if ext == ".docx":
        from docx import Document

        doc = Document(str(path))
        parts = [p.text for p in doc.paragraphs if p.text.strip()]
        for tbl in doc.tables:
            for row in tbl.rows:
                parts.append(" | ".join(c.text.strip() for c in row.cells))
        text = "\n".join(parts)
    elif ext == ".pdf":
        from pypdf import PdfReader

        reader = PdfReader(str(path))
        pages = [pg.extract_text() or "" for pg in reader.pages[:25]]
        text = "\n\n".join(pages)
    elif ext == ".csv":
        with path.open("r", encoding="utf-8", errors="replace", newline="") as f:
            rows = list(csv.reader(f))[:200]
        text = "\n".join(" | ".join(r) for r in rows)
    elif ext == ".json":
        obj = json.loads(path.read_text(encoding="utf-8", errors="replace"))
        text = json.dumps(obj, indent=2, ensure_ascii=False)
    elif ext in TEXT_EXTS:
        text = path.read_text(encoding="utf-8", errors="replace")
    else:
        raise MitraProblem(f"Unsupported document format: {ext}")
    if len(text) > max_chars:
        return text[:max_chars] + "\n…(truncated)"
    return text


def write_document(
    raw_path: str,
    content: str,
    allowed_root: Path | None = None,
    overwrite: bool = False,
) -> str:
    path, _ = resolve_user_path(raw_path, allowed_root, must_exist=False)
    if path.exists() and not overwrite:
        raise MitraProblem(f"{path.name} already exists. Set overwrite=true to replace.")
    path.parent.mkdir(parents=True, exist_ok=True)
    ext = path.suffix.lower()

    if ext == ".docx":
        from docx import Document

        doc = Document()
        for line in (content or "").splitlines():
            s = line.strip()
            if s.startswith("### "):
                doc.add_heading(s[4:], level=3)
            elif s.startswith("## "):
                doc.add_heading(s[3:], level=2)
            elif s.startswith("# "):
                doc.add_heading(s[2:], level=1)
            elif s.startswith("- ") or s.startswith("* "):
                doc.add_paragraph(s[2:], style="List Bullet")
            else:
                doc.add_paragraph(line)
        doc.save(str(path))
    elif ext == ".pdf":
        # Lightweight pure-Python valid PDF writer (zero extra C deps)
        _write_simple_pdf(path, content or "")
    elif ext == ".csv":
        # Accepts either raw CSV text or JSON list of rows/dicts
        text = content or ""
        try:
            parsed = json.loads(text)
            if isinstance(parsed, list) and parsed:
                buf = io.StringIO()
                if isinstance(parsed[0], dict):
                    w = csv.DictWriter(buf, fieldnames=list(parsed[0].keys()))
                    w.writeheader()
                    w.writerows(parsed)
                else:
                    w = csv.writer(buf)
                    w.writerows(parsed)
                text = buf.getvalue()
        except Exception:
            pass
        path.write_text(text, encoding="utf-8", newline="")
    elif ext == ".json":
        try:
            obj = json.loads(content)
            path.write_text(json.dumps(obj, indent=2, ensure_ascii=False), encoding="utf-8")
        except Exception:
            path.write_text(json.dumps({"content": content}, indent=2, ensure_ascii=False), encoding="utf-8")
    else:
        path.write_text(content or "", encoding="utf-8")

    return f"Saved document: {path}"


def _write_simple_pdf(path: Path, text: str) -> None:
    """Minimal multi-line ASCII/Latin-1 PDF generator (stdlib only)."""
    lines = []
    for raw in (text or "").splitlines():
        while len(raw) > 90:
            lines.append(raw[:90])
            raw = raw[90:]
        lines.append(raw)
    lines = lines[:55] or [""]

    def _pdf_esc(s: str) -> str:
        safe = s.encode("latin-1", errors="replace").decode("latin-1")
        return safe.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

    stream_lines = ["BT", "/F1 11 Tf", "50 760 Td", "14 TL"]
    for ln in lines:
        stream_lines.append(f"({_pdf_esc(ln)}) Tj T*")
    stream_lines.append("ET")
    stream_data = "\n".join(stream_lines).encode("latin-1")

    objs: list[bytes] = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n",
        f"4 0 obj << /Length {len(stream_data)} >> stream\n".encode("ascii") + stream_data + b"\nendstream endobj\n",
        b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objs:
        offsets.append(len(out))
        out.extend(obj)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(offsets)}\n".encode("ascii"))
    out.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    out.extend(f"trailer << /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii"))
    path.write_bytes(bytes(out))


def create_zip_archive(source_path: str, zip_path: str, allowed_root: Path | None = None) -> str:
    src, _ = resolve_user_path(source_path, allowed_root, must_exist=True)
    dst, _ = resolve_user_path(zip_path, allowed_root, must_exist=False)
    if dst.suffix.lower() != ".zip":
        dst = dst.with_suffix(".zip")
    dst.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with zipfile.ZipFile(str(dst), "w", compression=zipfile.ZIP_DEFLATED) as zf:
        if src.is_file():
            zf.write(str(src), arcname=src.name)
            count = 1
        else:
            for item in src.rglob("*"):
                if item.is_file() and Store.allowed_path(str(item)):
                    zf.write(str(item), arcname=str(item.relative_to(src)))
                    count += 1
    return f"Created archive {dst} ({count} file(s))."


def extract_zip_archive(zip_path: str, dest_dir: str, allowed_root: Path | None = None) -> str:
    zp, _ = resolve_user_path(zip_path, allowed_root, must_exist=True)
    dst, _ = resolve_user_path(dest_dir, allowed_root, must_exist=False)
    dst.mkdir(parents=True, exist_ok=True)
    dst_r = dst.resolve()
    count = 0
    with zipfile.ZipFile(str(zp), "r") as zf:
        for member in zf.infolist():
            # Prevent Zip Slip traversal
            target = (dst_r / member.filename).resolve()
            try:
                target.relative_to(dst_r)
            except ValueError:
                raise MitraProblem(f"Blocked unsafe zip member path: {member.filename}")
            zf.extract(member, str(dst_r))
            count += 1
    return f"Extracted {count} item(s) to {dst_r}."


def _send_to_recycle_bin(path: Path) -> bool:
    """Move a single file to Windows Recycle Bin using SHFileOperationW (recoverable delete)."""
    if os.name != "nt":
        return False
    class SHFILEOPSTRUCTW(ctypes.Structure):
        _fields_ = [
            ("hwnd", wintypes.HWND),
            ("wFunc", wintypes.UINT),
            ("pFrom", wintypes.LPCWSTR),
            ("pTo", wintypes.LPCWSTR),
            ("fFlags", wintypes.WORD),
            ("fAnyOperationsAborted", wintypes.BOOL),
            ("hNameMappings", ctypes.c_void_p),
            ("lpszProgressTitle", wintypes.LPCWSTR),
        ]
    FO_DELETE = 3
    FOF_SILENT = 0x0004
    FOF_NOCONFIRMATION = 0x0010
    FOF_ALLOWUNDO = 0x0040
    FOF_NOERRORUI = 0x0400
    op = SHFILEOPSTRUCTW()
    op.wFunc = FO_DELETE
    op.pFrom = str(path) + "\0\0"
    op.fFlags = FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_SILENT | FOF_NOERRORUI
    rc = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    return rc == 0 and not path.exists()


def delete_file_safe(raw_path: str, allowed_root: Path | None = None) -> str:
    path, _ = resolve_user_path(raw_path, allowed_root, must_exist=True)
    if path.is_dir():
        raise MitraProblem("Directory deletion is blocked for safety; delete individual files only.")
    try:
        from send2trash import send2trash

        send2trash(str(path))
        if not path.exists():
            return f"Moved to Recycle Bin: {path}"
    except Exception:
        pass
    if _send_to_recycle_bin(path):
        return f"Moved to Recycle Bin: {path}"
    raise MitraProblem(f"Could not move {path.name} to Recycle Bin safely (permanent unlink refused).")
