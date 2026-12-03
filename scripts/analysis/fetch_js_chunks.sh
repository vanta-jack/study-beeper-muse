#!/usr/bin/env bash
# Download the muse.ai JS chunks listed (one URL per line) in $1 into $2 (default js-chunks/, gitignored).
set -euo pipefail
list=${1:?url list}; out=${2:-js-chunks}
mkdir -p "$out"
# URLs come from a capture, so never interpolate them into a shell: pass them as argv.
grep -E '^https://muse\.ai/_next/[A-Za-z0-9._/@-]+$' "$list" \
  | xargs -P 16 -I{} curl -sS --fail --output-dir "$out" --remote-name --remote-header-name -- {}
ls "$out" | wc -l
