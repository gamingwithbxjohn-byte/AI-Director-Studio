#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
source scripts/env.sh
mkdir -p reports/smoke
failure=0

verify_video() {
  .venv/bin/python - "$1" <<'PY'
import subprocess
import sys

import cv2
import numpy as np
from studio_lib.media import probe

path = sys.argv[1]
video = next(s for s in probe(path, "-count_frames")["streams"] if s["codec_type"] == "video")
assert (video["width"], video["height"], video["nb_read_frames"]) == (640, 360, "24"), video
cap = cv2.VideoCapture(path)
ok, first = cap.read()
assert ok
cap.set(cv2.CAP_PROP_POS_FRAMES, 23)
ok, last = cap.read()
cap.release()
assert ok and np.count_nonzero(np.max(cv2.absdiff(first, last), axis=2) > 25) > 150, "Expected actual animation"
subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-f", "null", "-"], check=True)
PY
}

verify_png() {
  .venv/bin/python - "$1" "$2" "$3" <<'PY'
from PIL import Image
import sys
with Image.open(sys.argv[1]) as image:
    assert image.size == tuple(map(int, sys.argv[2:]))
    assert image.convert("RGB").entropy() > 1
    image.verify() if image.fp else None
PY
}

run() {
  local label=$1
  shift
  if "$@" > "reports/smoke/$label.log" 2>&1; then
    printf '%s PASS\n' "$label"
  else
    printf '%s FAIL (see reports/smoke/%s.log)\n' "$label" "$label" >&2
    failure=1
  fi
}

core() {
  .venv/bin/python - <<'PY'
import av
import cairosvg
import cv2
import numpy as np
from studio_lib.visuals import Scene
from studio_lib.render import pcm
import json

assert av.codecs_available and "h264" in av.codecs_available
assert cv2.imdecode(np.frombuffer(cairosvg.svg2png(bytestring=b'<svg xmlns="http://www.w3.org/2000/svg" width="8" height="8"><rect width="8" height="8" fill="red"/></svg>'), dtype=np.uint8), cv2.IMREAD_COLOR).shape == (8,8,3)
scene = Scene(json.load(open("examples/location-map.json")), {}, 30)
first = np.asarray(scene.frame(0, None))
last = scene.frame(119, None)
assert np.count_nonzero(first != np.asarray(last)) > 1000
last.save("reports/smoke/map.png")
PY
}

three() {
  rm -f reports/smoke/three.png
  timeout 70 node examples/three.mjs && verify_png reports/smoke/three.png 640 360
}

remotion() {
  rm -f reports/smoke/remotion.mp4
  timeout 110 node_modules/.bin/remotion render examples/remotion.tsx StudioTest reports/smoke/remotion.mp4 \
    --gl=swangle --concurrency=2 --browser-executable="$STUDIO_CHROMIUM" --log=warn &&
    verify_video reports/smoke/remotion.mp4
}

hyperframes() {
  rm -f reports/smoke/hyperframes.mp4
  timeout 100 node_modules/.bin/hyperframes render examples/hyperframes -o "$PWD/reports/smoke/hyperframes.mp4" \
    -w 1 -q draft --no-browser-gpu --strict &&
    verify_video reports/smoke/hyperframes.mp4
}

forma() {
  rm -f reports/smoke/forma.{png,glb}
  timeout 45 node_modules/.bin/forma eval --out reports/smoke/forma.glb --render reports/smoke/forma.png \
    --size 320 examples/forma.forma &&
    test "$(head -c 4 reports/smoke/forma.glb)" = glTF &&
    verify_png reports/smoke/forma.png 320 320
}

blender_cpu() {
  rm -f reports/smoke/blender.png
  timeout 60 blender -b -t 2 --factory-startup --python-exit-code 1 --python examples/blender.py \
    -- "$PWD/reports/smoke/blender.png" &&
    verify_png reports/smoke/blender.png 320 180
}

run core core
run playwright-three three
run hyperframes hyperframes
run forma forma
if command -v blender >/dev/null; then
  run blender blender_cpu
else
  printf 'blender SKIP (optional executable missing)\n'
fi
if [[ "${1:-}" == --with-remotion ]]; then
  run remotion remotion
else
  printf 'remotion SKIP (opt in for evaluation or if your use is covered by the Remotion license)\n'
fi
exit "$failure"
