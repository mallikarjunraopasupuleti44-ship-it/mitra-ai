#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p build/voice-fixtures
index=0
for phrase in 'Hey Mitra.' 'Mitra.' 'Open WhatsApp.' 'Safari open chey.' 'Hey Mitra, WhatsApp open chey.' 'Mitra, Safari open chey.' 'Mitra, VS Code open chey.' 'Mitra, Downloads folder open chey.' 'Mitra, naaku Java explain chey.' 'Mitra, em chesthunnav?' 'Good morning.' 'Open WhatsApp.' 'Safari open chey.' 'Can we meet tomorrow?' 'Cheppu, em kavali?' 'Open Calendar.' 'How are you?' 'Continue.' 'Yes.' 'No.'; do
    /usr/bin/say -v Rishi -o "build/voice-fixtures/$index.wav" --file-format=WAVE --data-format=LEF32@44100 "$phrase"
    index=$((index+1))
done
sandbox-exec -p '(version 1)(allow default)(deny network*)' build/suite voice-path "$@"
