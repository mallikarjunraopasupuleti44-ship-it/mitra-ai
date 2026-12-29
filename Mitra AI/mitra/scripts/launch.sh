#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
[[ -d build/Mitra.app ]] || scripts/build.sh
open build/Mitra.app
