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
2. Research by shot intent. Keyword searches default to photos. Use `--kind image` or `--kind video` to choose explicitly. Commons search and download work without a key. Add `--provider pexels` or `--provider pixabay` for stock results when the corresponding authorized API key is available. Review the match and provider terms before including a clip.
3. Run `./studio transcribe inputs/narration.wav projects/example/alignment.json --engine whisper --script inputs/script.txt`. Omit the script for observed transcription. Use `--engine pocketsphinx` for offline English forced alignment with an independent recognition pass. Review the independent recognition, confidence flags, and estimated timings. Use `./studio phrase projects/example/alignment.json "phrase to find"` to retrieve matching word indices and frame anchors. Review ambiguous repeats and flags by listening to the source.
4. Copy the structure of the demo's `projects/lunar-shadows/timeline.json`. Its scene definitions come from `examples/documentary-scenes.json`, and `examples/location-map.json` shows a schematic map with attribution and timed marker. Choose scene lengths from the narration and the documentary pacing and visual variety requirements below. Each scene supplies an integer `start_frame` and `frames`. Use contiguous ranges. The renderer fails if the narration extends beyond the timeline.
5. Run `./studio render projects/example/timeline.json outputs/example.mp4`. Matching scenes resume from `rendered/PROJECT/`. Use `--force` to regenerate them. The renderer validates winning media hashes and text boxes, encodes native RGB rasters, then muxes the video and narration. Keep generated outputs out of version control.

## Documentary pacing and visual variety

Apply these defaults to every documentary unless the user changes them for a particular edit. They are editorial acceptance requirements; a successful encode alone does not verify them.

- Plan a meaningful visual change every **5–7 seconds**. At the default 30 fps, normal shots span **150–210 frames**. No shot may exceed 7 seconds. The final shot may be shorter to finish exactly with the narration.
- A change must introduce a new relevant shot, viewpoint, location, diagram stage, or explanatory action. A slight zoom, crop, caption, color adjustment, or transition on the same image does not count by itself. A continuing map or diagram must reveal substantive new information.
- Do not recycle footage segments, still compositions, or animation sequences within the documentary. Mirroring, reversing, retiming, or recropping a previous shot still counts as repetition. A subject may return through a genuinely different shot or newly authored explanation.
- Build a shot list before editing. Record timeline start/end, narration beat, visual purpose, asset identifier, and source in/out points. Select different source ranges and inspect them for repeated content; different file names are not proof of unique footage.
- Match each visual to the spoken point. Use relevant licensed B-roll, layered cutouts, location maps, documents, and original 2.5D explanatory animation as appropriate. When suitable footage is unavailable, author a relevant illustration rather than insert unrelated filler. Identify illustrative or reconstructed material where viewers could otherwise mistake it for actual event footage.
- Before delivery, check every shot duration, duplicate assets and overlapping source ranges, and visually compare the rendered shots for repeated or near-identical content. Review the actual export for narration alignment, readable text, clean masks, smooth movement, and coherent transitions. Correct failures and record what was actually checked in the project's delivery report.
- Preserve the established narration-first workflow and no-background-music default. Export native 1080p with the existing file-level QA. Do not claim reference-level or full-length quality based solely on resolution, scene count, or a short technical demo.


## Selectable style: Vox-inspired Editorial

Select this mode by setting the timeline's top-level `"style": "vox-editorial"`. Existing photo, cutout, diagram, map and title scenes remain supported and can be mixed with the four new CPU-native scene kinds. The original styles and narration workflow remain unchanged.

- `editorial_evidence`: string title and attribution, evidence_type EXCERPT / PARAPHRASE / TEST EXAMPLE, 1–6 short lines, zero-based highlight_line.
- `editorial_collage`: string title and attribution, images array of 1–3 objects containing media (asset key) and caption. Use licensed photos or prepared transparent PNG cutouts.
- `editorial_chart`: string title and attribution, unit string, rows array of 1–5 label/value objects, finite nonnegative values and at least one positive value.
- `editorial_map`: string title and attribution, map_label SCHEMATIC or SOURCE MAP, paths arrays of normalized coordinate pairs, optional markers with xy and label. Use verified geographic geometry or identify the schematic as not to scale.

All scene types use the same contiguous start_frame and frames timeline. In this mode the validator rejects shots over seven seconds, nonfinal shots below five seconds, and identical scene specifications ignoring IDs and timing. This is not a perceptual duplicate detector: inspect near-duplicates, reused media and overlapping B-roll manually before delivery. Preserve the original voiceover, no music, 1920×1080 at 30 fps. Use hard cuts and narrative-timed internal reveals. Verify every evidence quotation, number and map; do not reproduce Vox branding or falsely imply affiliation. Do not use synthetic demo content as historical evidence. Deliver a clickable MP4 attachment, not only a cloud path.

Implementation: original Pillow/FFmpeg graphics, no new packages or paid API. Inspired by editorial techniques reviewed in https://github.com/Alisa0808/vox-director and https://github.com/SousekiL/vox-style-video; no upstream code copied. Remotion remains optional subject to its license. Four new scene classes rendered successfully in a separate CPU test (20 seconds, 600 frames, H.264 1080p30, full decode). Full integrated cloud render still requires verification.

## Find and download video B-roll

```bash
./studio search "Lawn Mower Racing GSR Kartway" --kind video --output projects/example/candidates.json
./studio fetch projects/example/candidates.json assets/cache/racing.ogv --kind video --index 0 --why "Shows racers cornering at the kartway"
```

Use `./studio source QUERY DESTINATION --kind video --why REASON` to select and download a rights-labeled Commons result by title and description in one step. Use `./studio search "File:…" --exact --kind video` to check a known Commons title. Commons may serve video as WebM or Ogg. Use the file's format for the destination suffix. Pexels and Pixabay search their respective video APIs and return a downloadable MP4 rendition. They report missing `PEXELS_API_KEY` and `PIXABAY_API_KEY` before making a request. Supply authorized keys in environment settings.

Downloads check the media kind and write a provenance sidecar with source URL, author, license, dimensions, duration, SHA-256, and editorial reason. Keep the credit and any license obligations with the edit.

## Scene authoring

- `photo` uses a still or a moving source, including `media_in_seconds` for a video in-point. Map the `media` key to a local path and optionally provide its SHA-256. Credit the source in `attribution`. Video sampling uses the frame active at each output timestamp for constant-frame-rate sources. A sample at or beyond the end of the source fails. Prepare a constant-frame-rate copy of variable-frame-rate media when precise timing matters.
- `cutout` uses the same source mapping, plus an `outline` of normalized image coordinates. Use it for a portrait, document excerpt, or object. Review the mask and background fill at the start, middle, and end of the move.
- `diagram` and `map` draw authored point arrays over a grid. Define `paths` with `points`, a fractional `reveal` range, optional `color`, `width`, and `arrow`. Use timed `labels` and `markers`. Attribute geography and mark schematic illustrations as such.
- `title` provides typography with optional frame-based fade-in. The same kinetic title and narration-driven level trace are available in other scenes. Use short, deliberately broken title and body lines. Add original diagrams or rights-cleared assets; use source-based captions for archival media and quotations.

The delivery report measures decoded narration loudness, true peak, clipping, envelope sync, exact frame count and presentation timestamps, rate, duration, and near-black frames. Text safety is checked on authored text during composition. Read `reports/PROJECT/qa.json`, open the decoded contact sheet and full-size hero frames, then play the actual MP4 and review cuts, visual artifacts, source accuracy, and each flagged narration anchor. The measured file-level audio offset does not measure individual word-timing error.

## Reference implementations and licenses

See [manifests/capabilities.json](manifests/capabilities.json) and [VERIFICATION.md](VERIFICATION.md). The project calls optional tools as separate programs. Their own package notices and terms apply. Wikimedia files carry individual reuse conditions. Keep authorization evidence for any optional sound effects and use a separate review when mixing them into a production.

Generated media, cached packages and models, project data, credentials, and local inputs belong in the ignored working directories. Use the existing checkout in an isolated cloud task. Create a worktree only when explicitly requested.
