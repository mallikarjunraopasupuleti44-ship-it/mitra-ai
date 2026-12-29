#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
test "$(uname)" = Darwin || { echo "Requires macOS"; exit 1; }
xcrun --find swiftc >/dev/null || { echo "Install Command Line Tools with xcode-select --install"; exit 1; }
command -v brew >/dev/null || { echo "Install Homebrew from https://brew.sh and retry"; exit 1; }
export HOMEBREW_NO_INSTALL_CLEANUP=1
brew list --versions whisper.cpp >/dev/null || brew install whisper.cpp
mkdir -p models
function fetchModel() {
  local name="$1" url="$2" hash="$3"
  if [[ ! -f "models/$name" ]]; then
    curl --proto '=https' --proto-redir '=https' -fL --retry 3 --continue-at - -o "models/$name.part" "$url"
    echo "$hash  models/$name.part" | shasum -a 256 --check
    mv "models/$name.part" "models/$name"
  fi
  echo "$hash  models/$name" | shasum -a 256 --check
}
ram=$(( $(sysctl -n hw.memsize) / 1073741824 ))
free=$(df -k . | tail -1 | awk '{print $4}')
echo "Detected $(uname -m) • macOS $(sw_vers -productVersion) • $ram GiB RAM"
[[ $free -gt 1048576 ]] || { echo "Keep at least 1 GiB free for local speech assets."; exit 1; }
fetchModel ggml-tiny.en.bin https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-tiny.en.bin 921e4cf8686fdd993dcd081a5da5b6c365bfde1162e72b08d75ac75289920b1f
fetchModel ggml-small.bin https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-small.bin 1be3a9b2063867b937e64e2ec7483364a79917e157fa98c5d94b5c1fffea987b
scripts/build.sh
echo "MITRA V6 built with MITRA Core. Open build/Mitra.app to start."
