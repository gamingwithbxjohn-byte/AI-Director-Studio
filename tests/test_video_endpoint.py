"""Regression for B-roll intervals sampled at a higher output frame rate."""
from pathlib import Path
import subprocess
import tempfile
import unittest

from PIL import Image

from studio_lib.visuals import HEIGHT, WIDTH, Scene


class VideoEndpointTest(unittest.TestCase):
    def test_ten_second_15_fps_source_at_30_fps(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory, "b-roll.mp4")
            subprocess.run(
                ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=64x48:rate=15",
                 "-frames:v", "150", "-c:v", "libx264", "-threads", "1", str(source)],
                check=True, timeout=15,
            )
            spec = {"kind": "photo", "media": "clip", "frames": 300, "attribution": "TEST PATTERN"}
            scene = Scene(spec, {"clip": source}, 30)
            try:
                picture = Image.new("RGB", (WIDTH, HEIGHT))
                for index in (298, 299):
                    scene.photo(picture, 0, index)
                    self.assertEqual(scene.last_video_frame, 149)
            finally:
                scene.video.release()

            with self.assertRaisesRegex(ValueError, "runs out before"):
                Scene(spec | {"frames": 301}, {"clip": source}, 30)
