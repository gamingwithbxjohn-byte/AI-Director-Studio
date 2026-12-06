# AI Director Studio

A cloud CPU workflow for narration-led documentary edits. The default delivery is native 1920×1080, 30 fps, H.264/AAC. The export carries the original narration at its original level, with trailing silence as needed and no added music.

## Start

From the existing checkout, run:

```bash
./studio install
./studio demo
./studio smoke
```

The installer uses the Linux x86-64 CPython 3.12 wheel lock and the npm integrity lock. It verifies the pinned Whisper model and uses the cloud machine's system Chromium. The demo renders two original scenes and runs decoded-output QA. The smoke command exercises local secondary engines on small scenes. Use `./studio smoke --with-remotion` for evaluation or when the Remotion license covers the intended use. Engine outputs and logs go in `reports/smoke/`.

## Produce an edit

1. Put narration, script, and authorized source files under `inputs/`. Keep reusable downloads under `assets/cache/` and incoming files under `downloads/`. Use a distinct project ID under `projects/` for each edit.
2. Research by shot intent. `./studio search "Apollo 11 lunar surface Aldrin" --output projects/example/candidates.json` lists Commons candidates without a key. `./studio source QUERY DESTINATION --why REASON` selects a rights-labeled Commons result by title and description and downloads it with a provenance sidecar. Review the match before inclusion. Use `./studio fetch CANDIDATES DESTINATION --index 0 --why REASON` to select a specific result. Both downloads probe the bytes and record the URL, source page, author, license, dimensions, duration, SHA-256, and editorial reason. Preserve the source metadata and credit text in your project. The Pexels and Pixabay adapters use provider-specific terms and report missing keys. Supply authorized keys in environment settings.
3. Run `./studio transcribe inputs/narration.wav projects/example/alignment.json --engine whisper --script inputs/script.txt`. Omit the script for observed transcription. Use `--engine pocketsphinx` for offline English forced alignment with an independent recognition pass. Review the independent recognition, confidence flags, and estimated timings. Use `./studio phrase projects/example/alignment.json "phrase to find"` to retrieve matching word indices and frame anchors. Review ambiguous repeats and flags by listening to the source.
4. Copy the structure of the demo's `projects/lunar-shadows/timeline.json`. Its scene definitions come from `examples/documentary-scenes.json`, and `examples/location-map.json` shows a schematic map with attribution and timed marker. Choose scene lengths from the narration and editorial pacing. Each scene supplies an integer `start_frame` and `frames`. Use contiguous ranges. The renderer fails if the narration extends beyond the timeline.
5. Run `./studio render projects/example/timeline.json outputs/example.mp4`. Matching scenes resume from `rendered/PROJECT/`. Use `--force` to regenerate them. The renderer validates winning media hashes and text boxes, encodes native RGB rasters, then muxes the video and narration. Keep generated outputs out of version control.

## Scene authoring

- `photo` uses a still or a moving source, including `media_in_seconds` for a video in-point. Map the `media` key to a local path and optionally provide its SHA-256. Credit the source in `attribution`.
- `cutout` uses the same source mapping, plus an `outline` of normalized image coordinates. Use it for a portrait, document excerpt, or object. Review the mask and background fill at the start, middle, and end of the move.
- `diagram` and `map` draw authored point arrays over a grid. Define `paths` with `points`, a fractional `reveal` range, optional `color`, `width`, and `arrow`. Use timed `labels` and `markers`. Attribute geography and mark schematic illustrations as such.
- `title` provides typography with optional frame-based fade-in. The same kinetic title and narration-driven level trace are available in other scenes. Use short, deliberately broken title and body lines. Add original diagrams or rights-cleared assets; use source-based captions for archival media and quotations.

The delivery report measures decoded narration loudness, true peak, clipping, envelope sync, exact frame count and presentation timestamps, rate, duration, and near-black frames. Text safety is checked on authored text during composition. Read `reports/PROJECT/qa.json`, open the decoded contact sheet and full-size hero frames, then play the actual MP4 and review cuts, visual artifacts, source accuracy, and each flagged narration anchor. The measured file-level audio offset does not measure individual word-timing error.

## Reference implementations and licenses

See [manifests/capabilities.json](manifests/capabilities.json) and [VERIFICATION.md](VERIFICATION.md). The project calls optional tools as separate programs. Their own package notices and terms apply. Wikimedia files carry individual reuse conditions. Keep authorization evidence for any optional sound effects and use a separate review when mixing them into a production.

Generated media, cached packages and models, project data, credentials, and local inputs belong in the ignored working directories. Use the existing checkout in an isolated cloud task. Create a worktree only when explicitly requested.
