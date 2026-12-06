"""Observed transcription, conservative script alignment and phrase lookups."""
from difflib import SequenceMatcher
from pathlib import Path
import re
import subprocess


def tokens(value):
    return re.findall(r"[a-z0-9]+(?:'[a-z0-9]+)?", value.lower().replace("’", "'"))


def pocket(audio, exact=None):
    from pocketsphinx import Decoder

    decoder = Decoder(samprate=16000, frate=100)
    if exact:
        unknown = sorted({word for word in exact if not decoder.lookup_word(word)})
        if unknown:
            raise ValueError("PocketSphinx alignment dictionary lacks: " + ", ".join(unknown))
        decoder.set_align_text(" ".join(exact))
    args = ["ffmpeg", "-v", "error", "-i", str(audio), "-map", "0:a:0",
            "-f", "s16le", "-ac", "1", "-ar", "16000", "-"]
    decoder.start_utt()
    with subprocess.Popen(args, stdout=subprocess.PIPE) as worker:
        while chunk := worker.stdout.read(32000):
            decoder.process_raw(chunk, False, False)
        if worker.wait():
            raise ValueError("Could not decode the narration")
    decoder.end_utt()
    if decoder.hyp() is None:
        return []
    return [
        {"word": normalized[0], "start": segment.start_frame / 100,
         "end": (segment.end_frame + 1) / 100, "probability": round(segment.prob, 3)}
        for segment in decoder.seg()
        if not segment.word.startswith(("<", "[")) and (normalized := tokens(re.sub(r"\(\d+\)$", "", segment.word)))
    ]


def whisper(audio, model_path):
    from faster_whisper import WhisperModel

    model_path = Path(model_path)
    if not (model_path / "model.bin").is_file():
        raise ValueError(f"Pinned Whisper model missing at {model_path}. Run ./studio model or choose --engine pocketsphinx")
    model = WhisperModel(str(model_path), device="cpu", compute_type="int8", cpu_threads=3, local_files_only=True)
    segments, _ = model.transcribe(str(audio), word_timestamps=True)
    return [
        {"word": word_token, "surface": word.word.strip(), "start": round(word.start, 3),
         "end": round(word.end, 3), "probability": round(word.probability, 3)}
        for segment in segments for word in (segment.words or []) for word_token in tokens(word.word)
    ]


def transcribe(audio, script=None, engine="pocketsphinx", model=None):
    observed = pocket(audio) if engine == "pocketsphinx" else whisper(audio, model)
    if not observed:
        raise ValueError("The recognizer returned no speech")
    for word in observed:
        word["status"] = "heard" if word["probability"] >= 0.45 else "low_confidence"
    result = {"engine": engine, "narration": str(audio), "observed": observed, "words": observed}
    if script is None:
        return result
    exact = tokens(script)
    matcher = SequenceMatcher(a=[word["word"] for word in observed], b=exact, autojunk=False)
    support = {block.b + i: observed[block.a + i] for block in matcher.get_matching_blocks() for i in range(block.size)}
    aligned = pocket(audio, exact) if engine == "pocketsphinx" else None
    forced = aligned if aligned and [word["word"] for word in aligned] == exact else None
    result["words"] = [
        dict((forced[i] if forced else support.get(i, {"word": word, "start": None, "end": None, "probability": None})),
             status=("script_agrees" if i in support and support[i]["probability"] >= 0.45
                     else "review_low_confidence" if i in support else "review_mismatch"))
        for i, word in enumerate(exact)
    ]
    result.update(script_alignment="acoustic forced alignment" if forced else "matched observed words",
                  independent_match_fraction=round(len(support) / max(1, len(exact)), 3),
                  needs_review=sum(item["status"].startswith("review") for item in result["words"]))
    return result


def phrase(result, query, fps=30):
    query_words = tokens(query)
    if not query_words:
        raise ValueError("Phrase must contain words")
    words = result["words"]
    result_words = [item["word"] for item in words]
    matches = []
    for i in range(len(words) - len(query_words) + 1):
        if result_words[i:i + len(query_words)] != query_words:
            continue
        matched = words[i:i + len(query_words)]
        start, end = matched[0]["start"], matched[-1]["end"]
        matches.append({"start": start, "end": end,
                        "start_frame": round(start * fps) if start is not None else None,
                        "end_frame": round(end * fps) if end is not None else None,
                        "word_indices": list(range(i, i + len(query_words))),
                        "needs_review": any(w["status"].startswith(("review", "low")) for w in matched)})
    return matches
