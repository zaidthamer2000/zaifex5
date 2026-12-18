"""Speech to text with faster-whisper (offline after the one-time model download)."""
from __future__ import annotations

from pathlib import Path
from typing import Iterable

from .. import engines, speech_models
from ..formats import Target, kind_of
from ..model import Cancelled, ConversionError, Context, MissingEngine
from ..util import run_cmd

NAME = "ai"
OUT_FORMATS = ("txt", "srt", "vtt")
MODELS = ("tiny", "base", "small", "medium", "large-v3")


def targets(path: Path) -> list[Target]:
    if kind_of(path) not in ("audio", "video"):
        return []
    ok = engines.have_module("faster_whisper") and engines.available("ffmpeg")
    miss = "" if ok else ("faster-whisper" if not engines.have_module("faster_whisper") else "FFmpeg")
    return [Target(t, NAME, ok, miss) for t in OUT_FORMATS]


def _clock(seconds: float, sep: str) -> str:
    ms = int(round(seconds * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}{sep}{ms:03d}"


def format_segments(segments: Iterable[tuple[float, float, str]], fmt: str) -> str:
    segs = [(a, b, t.strip()) for a, b, t in segments if t.strip()]
    if fmt == "txt":
        return "\n".join(t for _, _, t in segs) + "\n"
    if fmt == "srt":
        return "\n".join(f"{i}\n{_clock(a, ',')} --> {_clock(b, ',')}\n{t}\n" for i, (a, b, t) in enumerate(segs, 1))
    if fmt == "vtt":
        body = "\n".join(f"{_clock(a, '.')} --> {_clock(b, '.')}\n{t}\n" for a, b, t in segs)
        return "WEBVTT\n\n" + body
    raise ConversionError(f"Unsupported transcript format: {fmt}")


def parse_clock(value: str) -> float:
    """'01:02:03,500' / '02:03.5' / '7' -> seconds; raises ValueError."""
    parts = value.strip().replace(",", ".").split(":")
    if not 1 <= len(parts) <= 3:
        raise ValueError(value)
    total = 0.0
    for part in parts:
        number = float(part)
        if not 0 <= number < float("inf"):
            raise ValueError(value)
        total = total * 60 + number
    return total


def parse_srt(text: str) -> list[tuple[float, float, str]]:
    out = []
    for block in text.replace("\r\n", "\n").strip().split("\n\n"):
        lines = block.split("\n")
        at = next((i for i, l in enumerate(lines) if "-->" in l), None)
        if at is not None:
            start, end = lines[at].split("-->")
            out.append((parse_clock(start), parse_clock(end), "\n".join(lines[at + 1:]).strip()))
    return out


def read_wav_16k(path: Path):
    """Our own 16 kHz mono 16-bit WAV (made by FFmpeg) -> float32 samples, the form faster-whisper takes directly.

    faster-whisper otherwise decodes the file itself through PyAV, and a PyAV release that does not match it
    fails there ("open() got an unexpected keyword argument 'metadata_errors'"). This way PyAV is never used.
    """
    import wave

    import numpy as np
    with wave.open(str(path), "rb") as w:
        if (w.getnchannels(), w.getsampwidth(), w.getframerate()) != (1, 2, 16000):
            raise ConversionError("The prepared audio is not 16 kHz mono")
        raw = w.readframes(w.getnframes())
    return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0


def transcribe(src: Path, ext: str, ctx: Context) -> list[Path]:
    if not engines.have_module("faster_whisper"):
        raise MissingEngine("faster-whisper", "pip install faster-whisper")
    ffmpeg = engines.require("ffmpeg")
    opts = ctx.opts
    folder = speech_models.find(opts.whisper_model)
    if folder is None:
        if not opts.allow_download:
            raise ConversionError(f"The speech model '{opts.whisper_model}' is not installed. Download it from "
                                  f"Speech Studio (or run: zaidex model {opts.whisper_model}).")
        ctx.progress(0.01, "Downloading the speech model (once)")
        folder = speech_models.download(opts.whisper_model, cancel=ctx.cancel)
    wav = ctx.path("speech.wav")
    ctx.progress(0.02, "Preparing audio")
    rc, _, err = run_cmd([ffmpeg, "-hide_banner", "-nostdin", "-y", "-i", src, "-vn", "-ac", "1", "-ar", "16000",
                          "-c:a", "pcm_s16le", wav], ctx, timeout=7200)
    if rc != 0 or not wav.exists():
        raise ConversionError("This file has no audio that can be read")
    from faster_whisper import WhisperModel  # type: ignore
    ctx.used("faster-whisper")
    ctx.progress(0.05, "Loading the speech model")
    try:
        model = WhisperModel(str(folder), device="auto", compute_type="int8")
    except Exception as exc:
        raise ConversionError(f"The speech model could not be loaded: {exc}") from exc
    try:
        samples = read_wav_16k(wav)
        segments, info = model.transcribe(samples, language=opts.language or None, vad_filter=True, beam_size=5)
    except ConversionError:
        raise
    except Exception as exc:
        raise ConversionError(f"The speech could not be transcribed: {exc}") from exc
    collected = []
    total = float(getattr(info, "duration", 0) or 0)
    try:
        for seg in segments:
            ctx.check()
            collected.append((seg.start, seg.end, seg.text))
            if total:
                ctx.progress(0.1 + 0.88 * min(1.0, seg.end / total), "Transcribing")
    except Cancelled:
        raise
    except Exception as exc:
        raise ConversionError(f"The speech could not be transcribed: {exc}") from exc
    if not collected:
        ctx.warn("No speech was detected")
    out = ctx.path(f"result.{ext}")
    out.write_text(format_segments(collected, ext), encoding="utf-8-sig" if ext == "txt" else "utf-8")
    return [out]
