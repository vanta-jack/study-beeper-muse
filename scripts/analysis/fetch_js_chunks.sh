#!/usr/bin/env bash
# Download the muse.ai JS chunks listed (one URL per line) in $1 into $2 (default js-chunks/, gitignored).
set -euo pipefail
list=${1:?url list}; out=${2:-js-chunks}
mkdir -p "$out"
grep 'muse.ai/_next' "$list" | xargs -P 16 -I{} sh -c 'f="'"$out"'/$(basename "{}" | cut -d"?" -f1)"; curl -s -o "$f" "{}"'
ls "$out" | wc -l
