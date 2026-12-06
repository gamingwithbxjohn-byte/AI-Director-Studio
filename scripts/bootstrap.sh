#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
source scripts/env.sh
mkdir -p .cache assets/cache downloads inputs projects rendered outputs reports
exec 8>".cache/.install.lock"
flock -w 300 8

for program in git node npm python ffmpeg ffprobe curl timeout flock; do
  command -v "$program" >/dev/null || { printf 'Missing %s\n' "$program" >&2; exit 1; }
done
node -e 'const [major,minor]=process.versions.node.split(".").map(Number);if (major<22||(major===22&&minor<19)) process.exit(1)'
python -c 'import sys; assert sys.version_info[:2] == (3,12), "Use CPython 3.12 with this Linux x86_64 wheel lock"'
test "$(uname -m)" = x86_64
ffmpeg -hide_banner -encoders 2>/dev/null > .cache/ffmpeg-encoders.txt
ffmpeg -hide_banner -filters 2>/dev/null > .cache/ffmpeg-filters.txt
for encoder in libx264 aac; do grep -Eq "[[:space:]]$encoder[[:space:]]" .cache/ffmpeg-encoders.txt; done
for filter in overlay loudnorm flite; do grep -Eq "[[:space:]]$filter[[:space:]]" .cache/ffmpeg-filters.txt; done
test -r /usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf

py_lock=$(sha256sum requirements.lock)
if ! { test -x .venv/bin/python && test -f .venv/.studio-lock &&
       test "$(cat .venv/.studio-lock)" = "$py_lock" &&
       .venv/bin/python -c 'import av, cairosvg, cv2, faster_whisper, numpy, PIL, pocketsphinx, soundfile, yt_dlp, youtube_transcript_api'; }; then
  test -x .venv/bin/python || python -m venv .venv
  timeout 240 .venv/bin/python -m pip install --only-binary=:all: --require-hashes --timeout 15 --retries 2 -r requirements.lock
  printf '%s\n' "$py_lock" > .venv/.studio-lock
fi
.venv/bin/python -m pip check

node_lock=$(sha256sum package-lock.json)
if ! { test -f node_modules/.studio-lock && test "$(cat node_modules/.studio-lock)" = "$node_lock" &&
       npm ls --depth=0 >/dev/null; }; then
  timeout 240 npm ci --ignore-scripts --no-audit --no-fund --fetch-retries=2 --fetch-timeout=35000
  printf '%s\n' "$node_lock" > node_modules/.studio-lock
fi
if test -x "$STUDIO_CHROMIUM"; then
  "$STUDIO_CHROMIUM" --version
  if [[ -f /usr/lib/chromium/chromium ]] && ! sha256sum --check --status manifests/chromium.sha256; then
    printf '%s\n' 'System Chromium differs from the tested artifact. Run ./studio smoke to verify compatibility.' >&2
  fi
else
  printf '%s\n' 'System Chromium is required for the optional browser engines.' >&2
fi
if [[ "${1:-}" != --no-model ]]; then
  timeout 165 bash scripts/model.sh || printf '%s\n' 'Whisper model unavailable. PocketSphinx remains ready. Retry with ./studio model.' >&2
fi
printf '%s\n' 'Studio dependencies checked.'
