#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
scripts/build.sh test
build/suite
build/suite v3-graphics
build/suite restart
build/suite settings-save
build/suite settings-read
build/suite voice-tts
if [[ "$*" == *--desktop* ]]; then
  build/suite desktop
  build/suite apps
fi
if [[ "$*" == *--voice-actions* ]]; then
  scripts/voice-regression.sh --launch
  sandbox-exec -p '(version 1)(allow default)(deny network*)' build/suite conversation
fi
if [[ "$*" == *--offline* ]]; then
  sandbox-exec -p '(version 1)(allow default)(deny network*)' build/suite offline
  sandbox-exec -p '(version 1)(allow default)(deny network*)' build/suite voice-tts
  prefix="$(brew --prefix)"
  clang -I"$prefix/include" voice/Recognition.c tests/audio.c -L"$prefix/lib" -lwhisper -lggml -o build/audio
  bash scripts/fixtures.sh
  if [[ "$*" != *--voice-actions* ]]; then scripts/voice-regression.sh; fi
  sandbox-exec -p '(version 1)(allow default)(deny network*)' build/suite hands-free
  bash scripts/voice-test.sh
  bash scripts/mixed-test.sh
fi
