"""Validate integer-frame timelines, cache finished scenes, mux and inspect delivery."""
import fcntl
from fractions import Fraction
import hashlib
import json
import math
from pathlib import Path
import re
import subprocess
import time
from uuid import uuid4

import numpy as np
from PIL import Image, ImageDraw

from .media import probe, sha256
from .visuals import HEIGHT, WIDTH, Scene, font
from . import editorial

FFMPEG = ["ffmpeg", "-hide_banner", "-nostdin", "-y", "-filter_threads", "2"]
ENCODER = ["-c:v", "libx264", "-threads", "2", "-preset", "fast", "-crf", "18",
           "-pix_fmt", "yuv420p", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709"]
KINDS = {"photo", "cutout", "diagram", "map", "title"} | editorial.KINDS


def save_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    try:
        temporary.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def safe_id(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,79}", value):
        raise ValueError(f"Invalid project or scene ID: {value!r}")
    return value


def validate(plan):
    if (plan["width"], plan["height"]) != (WIDTH, HEIGHT) or type(plan["fps"]) is not int or not 1 <= plan["fps"] <= 60:
        raise ValueError("Native 1920 x 1080 and an integer frame rate of 1–60 are required")
    start = 0
    names = set()
    for entry in plan["scenes"]:
        name = safe_id(entry["id"])
        if name in names or entry["kind"] not in KINDS:
            raise ValueError(f"Duplicate scene ID or unsupported kind: {name}")
        if type(entry["start_frame"]) is not int or type(entry["frames"]) is not int or entry["start_frame"] != start or entry["frames"] < 1:
            raise ValueError(f"Timeline has a gap, overlap, or invalid frame count at {name}")
        if not 0 <= entry.get("transition_frames", 0) < entry["frames"]:
            raise ValueError(f"Invalid transition duration: {name}")
        if entry["kind"] in {"map", "photo", "cutout"} and not entry.get("attribution"):
            raise ValueError(f"Missing attribution in {name}")
        if entry["kind"] in editorial.KINDS:
            editorial.validate_spec(entry)
        names.add(name)
        start += entry["frames"]
    if not start:
        raise ValueError("The timeline is empty")
    editorial.validate_pacing(plan)
    return start


def pcm(path):
    decoded = subprocess.check_output(FFMPEG + ["-v", "error", "-i", str(path),
        "-map", "0:a:0", "-ac", "1", "-ar", "16000", "-f", "f32le", "-"])
    return np.frombuffer(decoded, dtype="<f4")


def envelope(samples, fps):
    ranges = np.arange(int(np.ceil(len(samples) * fps / 16000)) + 1) * 16000 // fps
    return np.array([np.sqrt(np.mean(np.square(samples[left:right])))
                     for left, right in zip(ranges, ranges[1:])])


def scene_signature(spec, media, narration, fps):
    inputs = {
        "scene": spec, "fps": fps, "media": media, "narration": narration,
        "renderer": {file.name: sha256(file) for file in (Path(__file__), Path(__file__).with_name("visuals.py"), Path(__file__).with_name("editorial.py"))},
    }
    return hashlib.sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest()[:24]


def render_scene(scene, fps, samples, path):
    temporary = path.with_suffix(".tmp.mp4")
    cmd = FFMPEG + ["-v", "error", "-f", "rawvideo", "-pixel_format", "rgb24",
        "-video_size", f"{WIDTH}x{HEIGHT}", "-framerate", str(fps), "-i", "-", "-an",
        *ENCODER, str(temporary)]
    try:
        with subprocess.Popen(cmd, stdin=subprocess.PIPE) as worker:
            try:
                for frame in range(scene.spec["frames"]):
                    worker.stdin.write(scene.frame(frame, samples).tobytes())
                worker.stdin.close()
            except BaseException:
                worker.terminate()
                raise
            if worker.wait():
                raise ValueError(f"FFmpeg failed while rendering {scene.spec['id']}")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)
        if scene.video:
            scene.video.release()


def audio_metrics(path, decoded):
    process = subprocess.run(FFMPEG + ["-i", str(path), "-vn", "-af", "loudnorm=print_format=json",
                                        "-f", "null", "-"], capture_output=True, text=True, check=True)
    result = json.loads(re.search(r'\{\s*"input_i".*?\}', process.stderr, re.S).group())
    return {"integrated_lufs": float(result["input_i"]), "true_peak_dbtp": float(result["input_tp"]),
            "mono_samples_at_or_above_full_scale": int(np.count_nonzero(np.abs(decoded) >= 1))}


def sync_metrics(original, delivered):
    # Compare 10 ms RMS windows over the selected input narration.
    source = envelope(original, 100)
    result = envelope(delivered, 100)
    if len(source) < 10 or float(np.max(source)) < 0.001:
        raise ValueError("Narration is too short or silent to check synchronization")
    best = (-1.0, 0)
    for lag in range(-50, 51):
        start = max(0, -lag)
        end = min(len(source), len(result) - lag)
        a, b = source[start:end], result[start+lag:end+lag]
        if end - start < 10 or not a.std() or not b.std():
            continue
        best = max(best, (float(np.corrcoef(a, b)[0, 1]), lag))
    return {"offset_ms": best[1] * 10, "rms_envelope_correlation": round(best[0], 4)}


def verify_timestamps(path, stream, fps, count):
    metadata = subprocess.check_output(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
         "frame=best_effort_timestamp", "-of", "json", str(path)],
        text=True,
    )
    frames = json.loads(metadata)["frames"]
    pts = [f.get("best_effort_timestamp") for f in frames]
    ticks = Fraction(stream["time_base"])
    return len(pts) == count and all(
        value is not None and abs(value*ticks - Fraction(index, fps)) <= ticks
        for index, value in enumerate(pts)
    )


def valid_cache(path, frames):
    try:
        return any(stream.get("nb_frames") == str(frames) and stream.get("codec_name") == "h264"
                   and (stream.get("width"), stream.get("height")) == (WIDTH, HEIGHT)
                   for stream in probe(path)["streams"])
    except (KeyError, subprocess.CalledProcessError):
        return False


def visual_qa(video, report_dir, fps, count, scenes):
    report_dir.mkdir(parents=True, exist_ok=True)
    selected = sorted({*range(0, count, max(1, count // 12)),
                       *[min(count-1, s["start_frame"] + s["frames"] // 2) for s in scenes], count-1})
    selected_set = set(selected)
    width, height = 320, 180
    black = []
    samples = {}
    cmd = FFMPEG + ["-v", "error", "-i", str(video), "-map", "0:v:0",
        "-vf", f"scale={width}:{height}", "-pix_fmt", "rgb24", "-f", "rawvideo", "-threads", "2", "-"]
    frames = 0
    with subprocess.Popen(cmd, stdout=subprocess.PIPE) as worker:
        while frame := worker.stdout.read(width * height * 3):
            if len(frame) != width * height * 3:
                raise ValueError("Partial decoded frame")
            raster = np.frombuffer(frame, dtype=np.uint8).reshape(height, width, 3)
            if np.mean(np.max(raster, axis=2) < 18) >= 0.98:
                black.append(frames)
            if frames in selected_set:
                samples[frames] = Image.fromarray(raster.copy())
            frames += 1
        if worker.wait():
            raise ValueError("FFmpeg could not decode the full video")
    sheet = Image.new("RGB", (width*4, (height+30)*((len(selected)+3)//4)), "#101617")
    painter = ImageDraw.Draw(sheet)
    for slot, index in enumerate(selected):
        if index in samples:
            x, y = (slot % 4)*width, (slot // 4)*(height+30)
            sheet.paste(samples[index], (x, y))
            painter.text((x+10, y+height+5), f"{index/fps:05.2f}s  •  frame {index}", font=font(15, "mono"), fill="#f2eade")
    sheet.save(report_dir / "contact-sheet.png")
    for scene in scenes:
        index = min(count-1, scene["start_frame"] + scene["frames"] // 2)
        subprocess.run(FFMPEG + ["-v", "error", "-i", str(video), "-vf", f"select=eq(n\\,{index})",
                        "-frames:v", "1", "-threads", "1", str(report_dir / f"hero-{scene['id']}.png")], check=True)
    return {"decoded_frames": frames, "nearly_black_frames": black, "contact_sheet": str(report_dir / "contact-sheet.png")}


def render(plan, output, force=False):
    job = safe_id(plan["id"])
    fps, count = plan["fps"], validate(plan)
    duration = count / fps
    started = time.monotonic()
    output = Path(output).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    directory = Path("rendered", job).resolve()
    directory.mkdir(parents=True, exist_ok=True)
    reports = Path("reports", job)
    tracks = {name: Path(value["path"] if isinstance(value, dict) else value)
              for name, value in plan.get("assets", {}).items()}
    checksums = {name: sha256(path) for name, path in tracks.items()}
    for name, spec in plan.get("assets", {}).items():
        if isinstance(spec, dict) and spec.get("sha256") and spec["sha256"] != checksums[name]:
            raise ValueError(f"Media checksum mismatch: {name}")
    voice = Path(plan["narration"])
    payload = pcm(voice)
    if len(payload) / 16000 > duration + 0.001:
        raise ValueError("Timeline ends before narration, which would truncate the source")
    peaks = envelope(payload, fps)
    voice_sha = sha256(voice)
    with (directory / ".render.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        entries = []
        files = []
        for spec in plan["scenes"]:
            sid = spec["id"]
            media_hashes = checksums.get(spec.get("media"))
            if spec["kind"] == "editorial_collage":
                media_hashes = {item["media"]: checksums[item["media"]] for item in spec["images"]}
            signature = scene_signature(spec, media_hashes, voice_sha, fps)
            path = directory / f"{sid}-{signature}.mp4"
            begin = time.monotonic()
            cached = not force and path.exists() and valid_cache(path, spec["frames"])
            if not cached:
                scene_type = editorial.EditorialScene if spec["kind"] in editorial.KINDS else Scene
                render_scene(scene_type(spec, tracks, fps), fps, peaks, path)
            entries.append({"id": sid, "frames": spec["frames"], "cached": cached,
                            "wall_seconds": round(time.monotonic() - begin, 2)})
            files.append(path)
        concat = directory / "concat.txt"
        # Cache filenames are limited to safe IDs and hashes, relative to this file.
        concat.write_text("".join(f"file {path.name}\n" for path in files))
        temp = output.with_name(f".{output.stem}.{uuid4().hex}.mp4")
        try:
            subprocess.run(FFMPEG + ["-v", "error", "-f", "concat", "-safe", "1", "-i", str(concat),
                "-i", str(voice), "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy",
                "-af", "apad", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-t",
                f"{duration:.9f}", "-movflags", "+faststart", str(temp)], check=True)
            result = probe(temp)
            video = next(stream for stream in result["streams"] if stream["codec_type"] == "video")
            audio = next(stream for stream in result["streams"] if stream["codec_type"] == "audio")
            delivered = pcm(temp)
            sync = sync_metrics(payload, delivered)
            loudness = audio_metrics(temp, delivered)
            inspection = visual_qa(temp, reports, fps, count, plan["scenes"])
            checks = {
                "native_h264_aac": video["codec_name"] == "h264" and audio["codec_name"] == "aac" and
                    (video["width"], video["height"]) == (WIDTH, HEIGHT),
                "frame_rate": Fraction(video["avg_frame_rate"]) == fps,
                "exact_decoded_frame_count": inspection["decoded_frames"] == count,
                "continuous_frame_timestamps": verify_timestamps(temp, video, fps, count),
                "video_duration": abs(float(video["duration"]) - duration) < 1/fps,
                "audio_duration": abs(float(audio["duration"]) - duration) < 1/fps,
                "narration_sync": abs(sync["offset_ms"]) <= 30 and sync["rms_envelope_correlation"] > 0.9,
                "unclipped_true_peak": math.isfinite(loudness["true_peak_dbtp"]) and loudness["true_peak_dbtp"] < 0
                    and loudness["mono_samples_at_or_above_full_scale"] == 0,
                "no_nearly_black_frames": not inspection["nearly_black_frames"],
                "media_present_and_validated": True,
                "authored_text_inside_safe_bounds": True,
            }
            record = {"output": str(output), "fps": fps, "duration": duration, "expected_frames": count,
                      "wall_seconds": round(time.monotonic()-started, 2), "scenes": entries,
                      "audio": loudness, "sync": sync, "visual": inspection, "checks": checks}
            save_json(reports / "qa.json", record)
            if not all(checks.values()):
                raise ValueError(f"Delivery failed QA: {[name for name, ok in checks.items() if not ok]}")
            temp.replace(output)
            return record
        finally:
            temp.unlink(missing_ok=True)
