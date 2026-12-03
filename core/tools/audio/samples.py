# Trailing-silence WAV trimming and automatic 10-sample error/recent audio archive
from __future__ import annotations

import json
import math
import os
import pathlib
import shutil
import struct
import time
import wave

import refine


def trim_trailing_silence(wav_path: pathlib.Path, threshold: int = 350,
                          pad_ms: int = 180, min_keep_ms: int = 400) -> pathlib.Path:
    """Trim dead silence from the end of a 16-bit mono PCM WAV; fail-safe to original."""
    try:
        with wave.open(str(wav_path), "rb") as wf:
            ch, sw, rate, nframes = wf.getnchannels(), wf.getsampwidth(), wf.getframerate(), wf.getnframes()
            if ch != 1 or sw != 2 or rate <= 0 or nframes <= 0:
                return wav_path
            pcm = wf.readframes(nframes)
    except (OSError, wave.Error, EOFError):
        return wav_path

    step = max(1, int(rate * 0.02))  # 20 ms frames
    total_samples = len(pcm) // 2
    if total_samples <= step:
        return wav_path

    last_active = 0
    for start in range(0, total_samples, step):
        end = min(total_samples, start + step)
        chunk = struct.unpack(f"<{end - start}h", pcm[start * 2:end * 2])
        rms = math.sqrt(sum(s * s for s in chunk) / len(chunk))
        if rms >= threshold:
            last_active = end

    keep_samples = max(last_active + int(rate * pad_ms / 1000), int(rate * min_keep_ms / 1000))
    keep_samples = min(total_samples, keep_samples)
    if (total_samples - keep_samples) < int(rate * 0.25):
        return wav_path

    tmp = wav_path.with_suffix(".trim.wav")
    try:
        with wave.open(str(tmp), "wb") as out:
            out.setnchannels(1)
            out.setsampwidth(2)
            out.setframerate(rate)
            out.writeframes(pcm[:keep_samples * 2])
        os.replace(tmp, wav_path)
    except (OSError, wave.Error):
        tmp.unlink(missing_ok=True)
    return wav_path


def _prune_bucket(samples_dir: pathlib.Path, prefix: str, keep: int) -> None:
    wavs = sorted(samples_dir.glob(f"{prefix}-*.wav"), key=lambda p: p.name)
    if keep <= 0:
        excess = wavs
    elif len(wavs) > keep:
        excess = wavs[:len(wavs) - keep]
    else:
        excess = []
    for old_wav in excess:
        old_wav.unlink(missing_ok=True)
        old_wav.with_suffix(".json").unlink(missing_ok=True)


def count_samples(samples_dir: pathlib.Path | None = None) -> dict[str, int]:
    target = samples_dir or (refine.state_dir() / "samples")
    if not target.is_dir():
        return {"flagged": 0, "recent": 0, "total": 0}
    flagged = len(list(target.glob("flagged-*.wav")))
    recent = len(list(target.glob("recent-*.wav")))
    return {"flagged": flagged, "recent": recent, "total": flagged + recent}


def save_sample(wav_path: pathlib.Path, meta: dict, flagged: bool,
                samples_dir: pathlib.Path | None = None,
                max_flagged: int = 5, max_recent: int = 5) -> pathlib.Path | None:
    """Persist WAV + A/B metadata into bounded flagged/recent FIFO buckets (total <= 10)."""
    if not wav_path.is_file():
        return None
    target = samples_dir or (refine.state_dir() / "samples")
    prefix = "flagged" if flagged else "recent"
    ts_ms = int(time.time() * 1000)
    try:
        target.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(target, 0o700)
        stem = f"{prefix}-{ts_ms}"
        out_wav = target / f"{stem}.wav"
        while out_wav.exists():
            ts_ms += 1
            stem = f"{prefix}-{ts_ms}"
            out_wav = target / f"{stem}.wav"
        shutil.copy2(wav_path, out_wav)
        os.chmod(out_wav, 0o600)
        payload = {"ts": round(ts_ms / 1000.0, 3), "bucket": prefix, **meta}
        out_json = target / f"{stem}.json"
        out_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                            encoding="utf-8", newline="\n")
        os.chmod(out_json, 0o600)
        _prune_bucket(target, "flagged", max_flagged)
        _prune_bucket(target, "recent", max_recent)
        return out_wav
    except OSError:
        return None
