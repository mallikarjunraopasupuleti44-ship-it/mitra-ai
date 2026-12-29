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
for item in 'Mitra, open VS Code.' 'Mitra, naaku Java loops explain chey.' 'Mitra, Safari open chey.' 'Mitra, React and TypeScript error enti?'; do
voiceSample Rishi "$item"
for lang in auto en; do
time sandbox-exec -p '(version 1)(allow default)(deny network*)' build/audio models/ggml-small.bin "$lang" 'React, Java, Python, GitHub, Vercel, localhost, TypeScript, VS Code, API' < build/sample.raw
done
done
