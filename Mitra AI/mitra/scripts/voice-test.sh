#!/bin/bash
set -eu
cd "$(dirname "$0")/.."
function voiceSample() {
    /usr/bin/say -v "$1" -o build/fixture.wav --file-format=WAVE --data-format=LEF32@16000 "$2"
    python3 -c 'import sys; d=open("build/fixture.wav","rb").read(); sys.stdout.buffer.write(d[d.index(b"data")+8:])' > build/sample.raw
    for hint in '' 'Hey Mitra. Mitra. Stop Mitra.'; do
        echo "$1 • $2 • $hint"
        sandbox-exec -p '(version 1)(allow default)(deny network*)' build/audio models/ggml-tiny.en.bin en "$hint" < build/sample.raw || echo 'No recognition'
    done
}
voiceSample Rishi 'Hey Mitra.'
voiceSample Rishi 'Mitra.'
voiceSample Rishi 'Stop, Mitra.'
voiceSample Samantha 'Hey Mitra.'
voiceSample Rishi 'Good morning.'
voiceSample Rishi 'Open Safari.'
