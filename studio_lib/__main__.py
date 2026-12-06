"""Command line entry point for research, timing, rendering and acceptance."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

from . import media, render, speech

MODEL = Path(".cache/models/faster-whisper-tiny.en")


def load(path):
    return json.loads(Path(path).read_text())


def result(payload, path=None):
    if path:
        render.save_json(path, payload)
    print(json.dumps(payload, indent=2, ensure_ascii=False))


def demo(force):
    demo_id = "lunar-shadows"
    project = Path("projects", demo_id)
    project.mkdir(parents=True, exist_ok=True)
    source = load("manifests/demo-source.json")
    asset_path = Path("assets/cache/apollo11-original.jpg")
    asset = media.download(source, asset_path, source["shot_match"], expected_sha=source["sha256"])
    render.save_json(project / "sources.json", [asset])
    voice = project / "test-narration.wav"
    script = ("On the Moon, sunlight casts long shadows. "
              "Those shadows reveal the shape of the ground.")
    temporary = project / ".narration.wav"
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-f", "lavfi",
                    "-i", f"flite=text='{script}':voice=slt", "-af", "adelay=1900,apad=pad_dur=0.7",
                    "-ac", "1", "-ar", "16000", str(temporary)], check=True)
    temporary.replace(voice)
    fallback = speech.transcribe(voice, script)
    engine = "whisper" if (MODEL / "model.bin").is_file() else "pocketsphinx"
    aligned = speech.transcribe(voice, script, engine, MODEL) if engine == "whisper" else fallback
    if engine == "whisper":
        render.save_json(project / "alignment-pocketsphinx.json", fallback)
        for word, check in zip(aligned["words"], fallback["words"]):
            if word["start"] is not None and check["start"] is not None:
                difference = round(abs(word["start"] - check["start"]), 3)
                word["engine_start_difference_seconds"] = difference
                if difference > 0.15 and word["status"] == "script_agrees":
                    word["status"] = "review_timing_disagreement"
        aligned["needs_review"] = sum(w["status"].startswith("review") for w in aligned["words"])
    anchors = {text: speech.phrase(aligned, text) for text in ("long shadows", "those shadows", "the ground")}
    indices = [match[0]["start_frame"] for match in anchors.values() if len(match) == 1]
    if len(indices) != len(anchors) or any(i is None for i in indices) or indices != sorted(set(indices)):
        raise ValueError("Required demo phrases did not align in order")
    if aligned["independent_match_fraction"] < 0.75:
        raise ValueError("Independent speech recognition did not support the demo script")
    render.save_json(project / "alignment.json", aligned | {"scene_anchors": anchors})
    scenes = load("examples/documentary-scenes.json")
    change = indices[1]
    scenes[0].update(start_frame=0, frames=change)
    scenes[1].update(start_frame=change, frames=300-change)
    plan = {"id": demo_id, "width": 1920, "height": 1080, "fps": 30,
            "narration": str(voice), "assets": {"apollo-photo": asset}, "scenes": scenes,
            "timing_source": str(project / "alignment.json"), "synthetic_test_narration": True}
    render.save_json(project / "timeline.json", plan)
    return render.render(plan, Path("outputs", "lunar-shadows.mp4"), force=force)


def parse():
    parser = argparse.ArgumentParser(prog="./studio")
    parser.add_argument("--commands", action="store_true", help="List production commands")
    commands = parser.add_subparsers(dest="command")
    run = commands.add_parser("demo", help="Build and inspect the native 1080p acceptance video")
    run.add_argument("--force", action="store_true")
    run = commands.add_parser("search", help="Find media candidates")
    run.add_argument("query")
    run.add_argument("--provider", choices=("commons", "pexels", "pixabay"), default="commons")
    run.add_argument("--kind", choices=("image", "video"), help="Filter by image or video (keyword default: image)")
    run.add_argument("--exact", action="store_true", help="Resolve an exact Wikimedia Commons file title")
    run.add_argument("--output", type=Path)
    run = commands.add_parser("source", help="Search and download a rights-labeled Commons result")
    run.add_argument("query")
    run.add_argument("destination", type=Path)
    run.add_argument("--why", required=True)
    run.add_argument("--kind", choices=("image", "video"), default="image")
    run = commands.add_parser("fetch", help="Download a reviewed media result and write provenance")
    run.add_argument("candidates", type=Path)
    run.add_argument("destination", type=Path)
    run.add_argument("--index", type=int, default=0)
    run.add_argument("--why", required=True)
    run.add_argument("--rightsholder-confirmed", action="store_true")
    run.add_argument("--sha256")
    run.add_argument("--kind", choices=("image", "video"), help="Require this media kind")
    run = commands.add_parser("transcribe", help="Transcribe, optionally align an exact script and flag mismatches")
    run.add_argument("audio", type=Path)
    run.add_argument("output", type=Path)
    run.add_argument("--script", type=Path)
    run.add_argument("--engine", choices=("pocketsphinx", "whisper"), default="pocketsphinx")
    run.add_argument("--model-dir", type=Path, default=MODEL)
    run = commands.add_parser("phrase", help="Look up timing and confidence for a phrase")
    run.add_argument("transcript", type=Path)
    run.add_argument("query")
    run.add_argument("--fps", type=int, default=30)
    run = commands.add_parser("render", help="Render an integer-frame timeline and run decoded-output QA")
    run.add_argument("timeline", type=Path)
    run.add_argument("output", type=Path)
    run.add_argument("--force", action="store_true")
    commands.add_parser("model", help="Fetch and verify the pinned Whisper model")
    return parser, parser.parse_args()


def main():
    parser, args = parse()
    try:
        if args.command == "demo":
            result(demo(args.force))
        elif args.command == "search":
            if args.exact and args.provider != "commons":
                raise ValueError("--exact is available for Commons")
            if args.provider == "commons":
                kind = args.kind if args.exact else (args.kind or "image")
                found = media.commons(args.query, exact=args.exact, kind=kind)
            else:
                found = media.stock(args.provider, args.query, kind=args.kind or "image")
            result(found, args.output)
        elif args.command == "source":
            candidate = media.select_commons(args.query, kind=args.kind)
            item = media.download(candidate, args.destination, args.why)
            result(item, args.destination.with_suffix(args.destination.suffix + ".json"))
        elif args.command == "fetch":
            source = load(args.candidates)
            candidate = source[args.index] if isinstance(source, list) else source
            item = media.download(candidate, args.destination, args.why, args.rightsholder_confirmed,
                                  args.sha256 or candidate.get("sha256"), kind=args.kind)
            result(item, args.destination.with_suffix(args.destination.suffix + ".json"))
        elif args.command == "transcribe":
            result(speech.transcribe(args.audio, args.script.read_text() if args.script else None,
                                     args.engine, args.model_dir), args.output)
        elif args.command == "phrase":
            result(speech.phrase(load(args.transcript), args.query, args.fps))
        elif args.command == "render":
            result(render.render(load(args.timeline), args.output, args.force))
        elif args.command == "model":
            subprocess.run(["bash", "scripts/model.sh"], check=True)
        else:
            parser.print_help()
    except (ValueError, OSError, KeyError, IndexError, subprocess.SubprocessError) as error:
        print(f"Studio: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
