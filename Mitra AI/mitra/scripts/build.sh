#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
export MACOSX_DEPLOYMENT_TARGET=14.0
prefix="$(brew --prefix)"
mkdir -p build
# Runtime Metal fallback for systems with only Command Line Tools.
python3 - <<'SYNC'
from pathlib import Path
shader = Path("graphics/MitraShaders.metal").read_text()
loader = Path("graphics/MitraShaderLibrary.swift")
current = loader.read_text()
prefix, found, _ = current.partition('    static let embeddedSource = #"""')
if not found:
    raise SystemExit("Missing embedded Metal source marker")
generated = prefix + found + "\n" + "".join(("    " + line if line else "") + "\n" for line in shader.splitlines()) + '    """#\n}\n'
if current != generated:
    loader.write_text(generated)
SYNC
object="build/Recognition.o"
if [[ "${1:-}" == test ]]; then object="build/Recognition-test.o"; fi
clang -O2 -I"$prefix/include" -c "voice/Recognition.c" -o "$object"
flags=(-swift-version 5 -module-cache-path build/cache -import-objc-header core/Bridge.h core/*.swift voice/*.swift automation/*.swift memory/*.swift education/*.swift vision/*.swift graphics/*.swift)
libs=("$object" -L"$prefix/lib" -lwhisper -lggml -lsqlite3)
if [[ ${1:-} == test ]]; then
  swiftc "${flags[@]}" -D MITRA_TESTS tests/*.swift "${libs[@]}" -o build/suite
  ln -sfn ../models build/models
  exit
fi
if [[ "${MITRA_RELEASE:-0}" == 1 ]]; then flags+=(-O -whole-module-optimization); fi
bundle="${MITRA_BUILD_PATH:-build/Mitra.app}"
rm -rf "$bundle/Contents/Resources/models"
mkdir -p "$bundle/Contents/"{MacOS,Resources/models}
swiftc "${flags[@]}" macos-app/*.swift "${libs[@]}" -o "$bundle/Contents/MacOS/Mitra"
cp macos-app/Info.plist "$bundle/Contents/"
if xcrun --find metal >/dev/null 2>&1 && xcrun --find metallib >/dev/null 2>&1; then
  if xcrun metal -c graphics/MitraShaders.metal -o build/MitraShaders.air 2>/dev/null; then
    xcrun metallib build/MitraShaders.air -o "$bundle/Contents/Resources/MitraShaders.metallib"
  fi
fi
if [[ ! -f build/Mitra.icns || scripts/Icon.swift -nt build/Mitra.icns ]]; then
  mkdir -p build/Mitra.iconset
  swift -module-cache-path build/cache scripts/Icon.swift
  iconutil -c icns build/Mitra.iconset -o build/Mitra.icns
fi
cp build/Mitra.icns "$bundle/Contents/Resources/"
for file in models/ggml-*.bin; do
  if [[ -f "$file" ]]; then cp -c "$file" "$bundle/Contents/Resources/models/" || cp "$file" "$bundle/Contents/Resources/models/"; fi
done
if [[ -d models/tts ]]; then
  cp -R models/tts "$bundle/Contents/Resources/models/"
fi
codesign --force --sign - --entitlements macos-app/Mitra.entitlements --identifier local.mitra.desktop "$bundle"
codesign --verify --strict "$bundle"
