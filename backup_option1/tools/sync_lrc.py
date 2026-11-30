#!/usr/bin/env python3
"""
tools/sync_lrc.py -- Auto-generate Enhanced LRC (.lrc) with exact per-word
<mm:ss.xx> timestamps from .mp3 + .txt lyrics using faster-whisper small.en.
"""
import os
import re
import sys
import glob
from difflib import SequenceMatcher
import av
import numpy as np
from faster_whisper import WhisperModel


def decode_16k_mono(mp3_path: str) -> np.ndarray:
    resampler = av.audio.resampler.AudioResampler(format="flt", layout="mono", rate=16000)
    chunks = []
    with av.open(mp3_path, mode="r") as container:
        for frame in container.decode(audio=0):
            for rf in resampler.resample(frame):
                chunks.append(rf.to_ndarray().reshape(-1))
        for rf in resampler.resample(None):
            chunks.append(rf.to_ndarray().reshape(-1))
    return np.concatenate(chunks).astype(np.float32) if chunks else np.zeros(0, dtype=np.float32)


def norm_word(w: str) -> str:
    return re.sub(r"[^a-z0-9']", "", w.lower())


def load_clean_lines(txt_path: str) -> list[str]:
    lines = []
    with open(txt_path, "r", encoding="utf-8") as f:
        for raw in f:
            s = raw.strip()
            if not s:
                continue
            if (s.startswith("[") and s.endswith("]")) or (s.startswith("(") and s.endswith(")")):
                continue
            lines.append(s)
    return lines


def fmt_ts(sec: float, lbr: str = "[", rbr: str = "]") -> str:
    if sec < 0:
        sec = 0.0
    ms = int(round(sec * 1000.0))
    mins = ms // 60000
    secs = (ms // 1000) % 60
    cs = (ms % 1000) // 10
    return f"{lbr}{mins:02d}:{secs:02d}.{cs:02d}{rbr}"


def align_track(model: WhisperModel, mp3_path: str, txt_path: str, lrc_path: str) -> None:
    lines = load_clean_lines(txt_path)
    if not lines:
        return

    # Keep exact display words per line (space-separated, matching platform.c word splitter)
    line_disp_words: list[list[str]] = [line.split() for line in lines]
    gt_flat: list[tuple[int, int, str]] = []
    for li, words in enumerate(line_disp_words):
        for wi, w in enumerate(words):
            gt_flat.append((li, wi, norm_word(w)))

    prompt = " ".join(lines)
    audio_16k = decode_16k_mono(mp3_path)
    segments, info = model.transcribe(
        audio_16k,
        language="en",
        word_timestamps=True,
        initial_prompt=prompt,
        vad_filter=False,
        beam_size=5,
    )

    asr_words: list[tuple[str, float, float]] = []
    for seg in segments:
        if not seg.words:
            continue
        for w in seg.words:
            nw = norm_word(w.word)
            if nw:
                asr_words.append((nw, float(w.start), float(w.end)))

    duration = float(info.duration or 140.0)
    gt_seq = [nw for _, _, nw in gt_flat]
    asr_seq = [nw for nw, _, _ in asr_words]
    sm = SequenceMatcher(None, gt_seq, asr_seq, autojunk=False)

    w_start: list[float | None] = [None] * len(gt_flat)
    w_end:   list[float | None] = [None] * len(gt_flat)

    direct_hits = 0
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            for k in range(i2 - i1):
                w_start[i1 + k] = asr_words[j1 + k][1]
                w_end[i1 + k]   = max(asr_words[j1 + k][1] + 0.12, asr_words[j1 + k][2])
                direct_hits += 1
        elif tag == "replace" and (i2 - i1) > 0 and (j2 - j1) > 0:
            t0 = asr_words[j1][1]
            t1 = max(t0 + 0.25, asr_words[j2 - 1][2])
            n_gt = i2 - i1
            for k in range(n_gt):
                w_start[i1 + k] = t0 + (t1 - t0) * (k / n_gt)
                w_end[i1 + k]   = t0 + (t1 - t0) * ((k + 1) / n_gt)

    # Interpolate any unmatched words smoothly between their matched neighbors
    matched = [i for i, t in enumerate(w_start) if t is not None]
    if not matched:
        for i in range(len(gt_flat)):
            w_start[i] = duration * (0.08 + 0.82 * i / max(1, len(gt_flat)))
            w_end[i]   = w_start[i] + 0.35
    else:
        fm = matched[0]
        for i in range(fm):
            w_start[i] = max(0.0, w_start[fm] - 0.32 * (fm - i))
            w_end[i]   = w_start[i] + 0.28
        lm = matched[-1]
        for i in range(lm + 1, len(gt_flat)):
            w_start[i] = min(duration - 0.2, w_end[lm] + 0.32 * (i - lm - 1))
            w_end[i]   = min(duration, w_start[i] + 0.30)
        for a, b in zip(matched, matched[1:]):
            if b - a > 1:
                ta = w_end[a]
                tb = max(ta + 0.15, w_start[b])
                gap = b - a - 1
                for k in range(1, gap + 1):
                    idx = a + k
                    w_start[idx] = ta + (tb - ta) * ((k - 1) / gap)
                    w_end[idx]   = ta + (tb - ta) * (k / gap)

    # Slight -0.06s perceptual lead so visual glow lands right on vocal attack,
    # and enforce monotonic order
    for i in range(len(gt_flat)):
        w_start[i] = max(0.0, w_start[i] - 0.06)
        w_end[i]   = max(w_start[i] + 0.12, w_end[i] - 0.04)
        if i > 0 and w_start[i] < w_start[i - 1] + 0.06:
            w_start[i] = w_start[i - 1] + 0.06
            if w_end[i] < w_start[i] + 0.12:
                w_end[i] = w_start[i] + 0.12

    # Write Enhanced LRC: [line_start]<w0_start>word0 <w1_start>word1 ...<last_end>
    out_lines = []
    flat_idx = 0
    for li, words in enumerate(line_disp_words):
        if not words:
            continue
        l_start = w_start[flat_idx]
        parts = []
        last_e = l_start + 0.3
        for w in words:
            parts.append(f"{fmt_ts(w_start[flat_idx], '<', '>')}{w}")
            last_e = w_end[flat_idx]
            flat_idx += 1
        out_lines.append(f"{fmt_ts(l_start, '[', ']')}{' '.join(parts)}{fmt_ts(last_e, '<', '>')}")

    with open(lrc_path, "w", encoding="utf-8") as out:
        out.write("\n".join(out_lines) + "\n")

    print(f"  -> {os.path.basename(lrc_path)}: {len(out_lines)} lines, {direct_hits}/{len(gt_flat)} exact word hits")


def main() -> None:
    tracks_dir = sys.argv[1] if len(sys.argv) > 1 else "./tracks"
    print("Loading faster-whisper small.en (int8)...")
    model = WhisperModel("small.en", device="cpu", compute_type="int8")
    mp3s = sorted(glob.glob(os.path.join(tracks_dir, "*.mp3")))
    for mp3 in mp3s:
        stem = os.path.splitext(mp3)[0]
        txt = stem + ".txt"
        lrc = stem + ".lrc"
        if os.path.exists(txt):
            align_track(model, mp3, txt, lrc)
    print("Done.")


if __name__ == "__main__":
    main()
