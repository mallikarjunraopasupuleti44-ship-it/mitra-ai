#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
for label in 'Hey Mitra' 'Mitra' 'Stop Mitra' 'Good morning' 'Mixed'; do
  text="$label."
  if [[ "$label" == Mixed ]]; then text='Mitra, React and TypeScript error enti?';fi
  if [[ "$label" == 'Stop Mitra' ]]; then text='Stop, Mitra.';fi
  /usr/bin/say -v Rishi -o build/fixture.wav --file-format=WAVE --data-format=LEF32@16000 "$text"
  python3 -c 'import sys; d=open("build/fixture.wav","rb").read(); sys.stdout.buffer.write(d[d.index(b"data")+8:])' > "build/$label.raw"
done
sandbox-exec -p '(version 1)(allow default)(deny network*)' build/suite speech
