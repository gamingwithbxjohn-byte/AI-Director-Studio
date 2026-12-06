# Verification

Cloud Linux x86-64 offered four CPU cores, a 32 GiB memory cap, and about 60 GiB of free workspace disk at the start. Node 24.22.3, npm 11.19.1, CPython 3.12.14, and Debian FFmpeg/ffprobe 7.1.5 were used. The package artifacts and system Chromium fingerprint are recorded in the lockfiles and capability manifest.

## Acceptance

- **Lunar Shadows** is an original 10-second native 1920×1080/30 fps H.264/AAC short composed from 300 RGB frames. It uses a public-domain Apollo 11 photograph downloaded from Wikimedia Commons, a separately composited moving subject, original vector-style line animation, and test-only offline Flite narration. The corrected decoded contact sheet and full-size hero frames were inspected. System Chromium played through all 300 frames.
- **Speech** used the pinned faster-whisper tiny.en model after all model hashes were verified. The recognizer matched all 15 script words and returned ordered phrase timestamps. PocketSphinx supplied a separate acoustic comparison. Six words were flagged for manual confidence or cross-engine timing review. The render uses frame 151 for the phrase-led scene change.
- **Delivery QA** verified the exact presentation timestamps, 300 decoded frames, no near-black frames, protected authored text bounds, and the media hash. Decoded audio measured −16.94 LUFS, −3.49 dBTP, and zero mono samples at or above full scale. Source-to-output RMS envelope correlation was 1.0000 at a measured 0 ms offset with 10 ms analysis windows. This measures mux sync. Word timings remain estimates.
- **Runtime** took 25.98 seconds for both fresh scenes, mux, and decoded QA. A resumed run reused both scene caches, took 5.00 seconds with decoded QA, and reproduced the MP4 SHA-256.
- **Research** passed both reviewed and automatic Commons downloads. Both stock adapters reported their missing key. The linked Drive folder loaded, but the folder metadata did not establish audio reuse rights. The demo used no vault files or background music.

## Tooling

System Chromium passed Playwright and Three.js software-WebGL rendering. Remotion and HyperFrames each rendered and decoded 24 animated frames. Forma produced a mesh, GLB and 320-pixel image. Blender 4.3.2 produced a headless Cycles CPU still. The original locator example and SVG/PyAV smoke checks passed. See the [capability manifest](manifests/capabilities.json) for version, license and scope.

The bundled Chrome download redirected to policy-blocked `storage.googleapis.com`. The supported system Chromium was used. Live YouTube transcript access encountered proxy restrictions at `www.youtube.com`. The installed Blender version falls below the separate upstream blender-skills requirement. Optional stock search requires authorized provider keys.

## Video sourcing and timing follow-up

- **Commons live, keyless**. Keyword search, exact-title lookup, reviewed fetch and automatic sourcing all passed. Both download paths produced identical bytes and recorded attribution and rights metadata. FFmpeg decoded all 257 frames of the 12.85-second Theora/Ogg racing clip. The matched image search and photo fetch also passed. [Royalbroil, CC BY 3.0](https://commons.wikimedia.org/wiki/File:Lawn_Mower_Racing_GSR_Kartway_May_2008.ogv)
- **Pexels and Pixabay**. Video endpoint selection, MP4 rendition mapping and the existing photo endpoints passed against API response fixtures. Both live commands reported their missing keys. Live searches and downloads require authorized credentials.
- **Unequal frame rates**. The focused regression samples frames 298 and 299 of a 30 fps scene from frame 149 of a 150-frame, 15 fps source. A 301-frame request fails because its final sample lands at EOF. The downloaded 20 fps Commons clip also sampled through its last frame in a 30 fps scene.
