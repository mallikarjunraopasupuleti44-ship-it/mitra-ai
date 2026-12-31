"""Hardware detection, resource profiles (Eco/Balanced/Performance), and real latency metrics."""
from __future__ import annotations

import collections
import os
import platform
import shutil
import threading
import time
from pathlib import Path
from typing import Any

from .contracts import ResourceProfile


PROFILE_SETTINGS: dict[str, dict[str, Any]] = {
    ResourceProfile.ECO.value: {
        "maxLoadedHeavyModels": 1,
        "unloadIdleSeconds": 120,
        "screenSampleSeconds": 12.0,
        "maxContextMessages": 6,
        "ollamaKeepAlive": "2m",
        "whisperPreference": "tiny",
    },
    ResourceProfile.BALANCED.value: {
        "maxLoadedHeavyModels": 2,
        "unloadIdleSeconds": 300,
        "screenSampleSeconds": 6.0,
        "maxContextMessages": 12,
        "ollamaKeepAlive": "5m",
        "whisperPreference": "auto",
    },
    ResourceProfile.PERFORMANCE.value: {
        "maxLoadedHeavyModels": 3,
        "unloadIdleSeconds": 900,
        "screenSampleSeconds": 2.5,
        "maxContextMessages": 24,
        "ollamaKeepAlive": "15m",
        "whisperPreference": "small",
    },
}


class PerformanceManager:
    def __init__(self, profile: str = "balanced") -> None:
        self._lock = threading.RLock()
        self.profile = profile if profile in PROFILE_SETTINGS else ResourceProfile.BALANCED.value
        self._latencies: dict[str, collections.deque[float]] = {}
        self._loaded_components: dict[str, float] = {}
        self._hw_cache: dict[str, Any] | None = None
        self._hw_enriching = False

    def set_profile(self, profile: str) -> dict[str, Any]:
        p = (profile or "").strip().lower()
        if p in PROFILE_SETTINGS:
            with self._lock:
                self.profile = p
        return self.config()

    def config(self) -> dict[str, Any]:
        with self._lock:
            return {"profile": self.profile, **PROFILE_SETTINGS[self.profile]}

    def _enrich_windows_hw_async(self) -> None:
        if os.name != "nt":
            return
        with self._lock:
            if self._hw_enriching:
                return
            self._hw_enriching = True

        def worker() -> None:
            try:
                import json
                from . import automation

                res_cpu = automation._run_ps(
                    "(Get-CimInstance Win32_Processor | Select-Object -First 1 -ExpandProperty Name)", timeout=5
                )
                cpu_name = " ".join(res_cpu.stdout.strip().split()) if res_cpu.returncode == 0 and res_cpu.stdout.strip() else ""
                gpu_name = ""
                gpu_vram_gb = 0.0
                res_gpu = automation._run_ps(
                    "Get-CimInstance Win32_VideoController | Select-Object -First 1 Name,AdapterRAM | ConvertTo-Json -Compress",
                    timeout=5,
                )
                if res_gpu.returncode == 0 and res_gpu.stdout.strip():
                    g = json.loads(res_gpu.stdout)
                    gpu_name = " ".join(str(g.get("Name") or "").split())
                    vram = g.get("AdapterRAM") or 0
                    if isinstance(vram, (int, float)) and vram > 0:
                        gpu_vram_gb = round(vram / (1 << 30), 2)
                with self._lock:
                    if self._hw_cache is not None:
                        if cpu_name:
                            self._hw_cache["cpuName"] = cpu_name
                        if gpu_name:
                            self._hw_cache["gpuName"] = gpu_name
                            self._hw_cache["gpuVramGiB"] = gpu_vram_gb
                            gl_low = gpu_name.lower()
                            backends = ["cpu-int8"]
                            if any(k in gl_low for k in ("nvidia", "rtx", "gtx")):
                                backends.extend(["cuda", "directml"])
                            elif "amd" in gl_low or "radeon" in gl_low:
                                backends.extend(["rocm/vulkan (ollama)", "directml"])
                            elif "intel" in gl_low:
                                backends.append("directml")
                            self._hw_cache["accelerationBackends"] = backends
            except Exception:
                pass
            finally:
                with self._lock:
                    self._hw_enriching = False

        threading.Thread(target=worker, daemon=True).start()

    def detect_hardware(self, force: bool = False, sync_wmi: bool = False) -> dict[str, Any]:
        if self._hw_cache and not force:
            # Refresh live available RAM & disk only (<1ms)
            hw = dict(self._hw_cache)
            try:
                import psutil

                vm = psutil.virtual_memory()
                hw["availableRamGiB"] = round(vm.available / (1 << 30), 2)
                hw["ramUsedPercent"] = round(vm.percent, 1)
                du = psutil.disk_usage(str(Path.home()))
                hw["diskFreeGiB"] = round(du.free / (1 << 30), 1)
            except Exception:
                pass
            return hw

        cpu_name = platform.processor() or "Unknown CPU"
        cores = os.cpu_count() or 1
        phys_cores = cores
        total_ram = 0.0
        avail_ram = 0.0
        ram_pct = 0.0
        disk_free = 0.0
        gpu_name = "Integrated / Detecting…"
        gpu_vram_gb = 0.0
        backends = ["cpu-int8"]

        try:
            import psutil

            vm = psutil.virtual_memory()
            total_ram = vm.total / (1 << 30)
            avail_ram = vm.available / (1 << 30)
            ram_pct = vm.percent
            phys_cores = psutil.cpu_count(logical=False) or cores
            du = psutil.disk_usage(str(Path.home()))
            disk_free = du.free / (1 << 30)
        except Exception:
            try:
                disk_free = shutil.disk_usage(str(Path.home())).free / (1 << 30)
            except OSError:
                pass

        if os.name == "nt" and sync_wmi:
            try:
                import json
                from . import automation

                res_cpu = automation._run_ps(
                    "(Get-CimInstance Win32_Processor | Select-Object -First 1 -ExpandProperty Name)", timeout=5
                )
                if res_cpu.returncode == 0 and res_cpu.stdout.strip():
                    cpu_name = " ".join(res_cpu.stdout.strip().split())
                res_gpu = automation._run_ps(
                    "Get-CimInstance Win32_VideoController | Select-Object -First 1 Name,AdapterRAM | ConvertTo-Json -Compress",
                    timeout=5,
                )
                if res_gpu.returncode == 0 and res_gpu.stdout.strip():
                    g = json.loads(res_gpu.stdout)
                    gpu_name = " ".join(str(g.get("Name") or gpu_name).split())
                    vram = g.get("AdapterRAM") or 0
                    if isinstance(vram, (int, float)) and vram > 0:
                        gpu_vram_gb = round(vram / (1 << 30), 2)
            except Exception:
                pass

        gl_low = gpu_name.lower()
        if "nvidia" in gl_low or "rtx" in gl_low or "gtx" in gl_low:
            backends.extend(["cuda", "directml"])
        elif "amd" in gl_low or "radeon" in gl_low:
            backends.extend(["rocm/vulkan (ollama)", "directml"])
        elif "intel" in gl_low:
            backends.append("directml")

        # Recommend profile from actual available + total RAM
        if avail_ram < 5.0 or total_ram < 10.0:
            rec_profile = ResourceProfile.ECO.value
        elif total_ram >= 28.0 and avail_ram >= 12.0:
            rec_profile = ResourceProfile.PERFORMANCE.value
        else:
            rec_profile = ResourceProfile.BALANCED.value

        hw = {
            "os": f"{platform.system()} {platform.release()} ({platform.version()})",
            "arch": platform.machine(),
            "cpuName": cpu_name,
            "physicalCores": phys_cores,
            "logicalCores": cores,
            "totalRamGiB": round(total_ram, 2),
            "availableRamGiB": round(avail_ram, 2),
            "ramUsedPercent": round(ram_pct, 1),
            "gpuName": gpu_name,
            "gpuVramGiB": gpu_vram_gb,
            "accelerationBackends": backends,
            "diskFreeGiB": round(disk_free, 1),
            "recommendedProfile": rec_profile,
        }
        with self._lock:
            self._hw_cache = hw
        if os.name == "nt" and not sync_wmi:
            self._enrich_windows_hw_async()
        return dict(hw)

    def mark_loaded(self, component: str) -> None:
        with self._lock:
            self._loaded_components[component] = time.time()

    def mark_unloaded(self, component: str) -> None:
        with self._lock:
            self._loaded_components.pop(component, None)

    def can_load_concurrently(self, component: str) -> bool:
        """Gate sequential loading on memory-constrained systems."""
        with self._lock:
            cfg = PROFILE_SETTINGS[self.profile]
            if component in self._loaded_components:
                return True
            if len(self._loaded_components) >= cfg["maxLoadedHeavyModels"]:
                return False
        hw = self.detect_hardware()
        return float(hw.get("availableRamGiB", 0)) >= 1.5

    def idle_components(self) -> list[str]:
        now = time.time()
        with self._lock:
            ttl = float(PROFILE_SETTINGS[self.profile]["unloadIdleSeconds"])
            return [name for name, ts in self._loaded_components.items() if now - ts > ttl]

    def record_latency(self, bucket: str, ms: float) -> None:
        with self._lock:
            q = self._latencies.setdefault(bucket, collections.deque(maxlen=60))
            q.append(max(0.0, float(ms)))

    def metrics_snapshot(self) -> dict[str, Any]:
        with self._lock:
            stats: dict[str, dict[str, float]] = {}
            for k, q in self._latencies.items():
                if not q:
                    continue
                vals = sorted(q)
                avg = sum(vals) / len(vals)
                p95 = vals[min(len(vals) - 1, int(len(vals) * 0.95))]
                stats[k] = {"avgMs": round(avg, 2), "p95Ms": round(p95, 2), "samples": float(len(vals))}
            return {
                "profile": self.profile,
                "loadedComponents": list(self._loaded_components.keys()),
                "latencies": stats,
            }
