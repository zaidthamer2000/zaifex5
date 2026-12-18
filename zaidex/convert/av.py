"""Audio and video (the FFmpeg that ships with ZAIDEX): conversion, trimming, merging, size limits, metadata."""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import Optional

from .. import engines
from ..formats import AUDIO, VIDEO, Target, canon, kind_of
from ..model import ConversionError, Context, MissingEngine, TargetUnreachable
from ..util import ext_of, human_size, run_cmd

NAME = "ffmpeg"

AUDIO_OUT = {
    "mp3": ["-c:a", "libmp3lame"], "m4a": ["-c:a", "aac"], "aac": ["-c:a", "aac"],
    "ogg": ["-c:a", "libvorbis"], "opus": ["-c:a", "libopus"], "wma": ["-c:a", "wmav2"],
    "wav": ["-c:a", "pcm_s16le"], "flac": ["-c:a", "flac"], "aiff": ["-c:a", "pcm_s16be"],
}
LOSSY_AUDIO = {"mp3", "m4a", "aac", "ogg", "opus", "wma"}
VIDEO_OUT = ("mp4", "mkv", "mov", "webm", "avi", "wmv", "flv", "mpg", "gif")
FRAME_OUT = ("jpg", "png")
SIZE_TARGET_VIDEO = {"mp4", "mkv", "mov", "webm"}
CODEC_CONTAINERS = {"h264": {"mp4", "mkv", "mov"}, "h265": {"mp4", "mkv", "mov"}, "vp9": {"webm", "mkv"}}


def targets(path: Path) -> list[Target]:
    kind, src = kind_of(path), canon(ext_of(path))
    ok = engines.available("ffmpeg")
    miss = "" if ok else "FFmpeg"
    if kind == "image" and src == "gif":                      # animated GIF -> real video
        return [Target(t, NAME, ok, miss) for t in ("mp4", "webm")]
    if kind == "audio":
        return [Target(t, NAME, ok, miss) for t in AUDIO_OUT if t != src]
    if kind == "video":
        return ([Target(t, NAME, ok, miss) for t in VIDEO_OUT if t != src]
                + [Target(t, NAME, ok, miss) for t in AUDIO_OUT]
                + [Target(t, NAME, ok, miss) for t in FRAME_OUT])
    return []


# ------------------------------------------------------------------------------ probing
_DURATION = re.compile(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)")
_BITRATE = re.compile(r"bitrate:\s*(\d+)\s*kb/s")
_STREAM = re.compile(r"^\s*Stream #\d+:\d+[^:]*:\s*(Video|Audio|Subtitle|Attachment|Data):\s*(.*)$")
_SIZE = re.compile(r"(?<![0-9a-fA-Fx])(\d{2,5})x(\d{2,5})(?![0-9a-fA-Fx])")
_FPS = re.compile(r"(\d+(?:\.\d+)?)\s*fps")
_KBS = re.compile(r"(\d+)\s*kb/s")
_TAG = re.compile(r"^ {4}(\S[^:]*?)\s*:\s?(.*)$")
_CHANNELS = {"mono": 1, "stereo": 2, "2.1": 3, "quad": 4, "5.0": 5, "5.1": 6, "7.1": 8}


def parse_probe(text: str) -> dict:
    """Read the information FFmpeg prints for an input file (no separate ffprobe is needed)."""
    info = {"duration": 0.0, "video": None, "audio": None, "tags": {}, "cover": False, "bitrate_k": 0}
    m = _DURATION.search(text)
    if m:
        info["duration"] = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    b = _BITRATE.search(text)
    if b:
        info["bitrate_k"] = int(b.group(1))
    in_format_meta = False
    for line in text.splitlines():
        if line.startswith("  Metadata:"):
            in_format_meta = True
            continue
        if line.startswith("  Duration:") or line.lstrip().startswith("Stream #"):
            in_format_meta = False
        if in_format_meta:
            t = _TAG.match(line)
            if t:
                info["tags"][t.group(1).strip()] = t.group(2).strip()
        s = _STREAM.match(line)
        if not s:
            continue
        kind, rest = s.group(1), s.group(2)
        kbs = _KBS.search(rest)
        if kind == "Video":
            if "attached pic" in rest:
                info["cover"] = True
                continue
            if info["video"] is None:
                size = _SIZE.search(rest)
                fps = _FPS.search(rest)
                info["video"] = {"codec": rest.split(" ")[0].strip(","),
                                 "width": int(size.group(1)) if size else 0,
                                 "height": int(size.group(2)) if size else 0,
                                 "fps": float(fps.group(1)) if fps else 25.0,
                                 "bitrate_k": int(kbs.group(1)) if kbs else 0}
        elif kind == "Audio" and info["audio"] is None:
            hz = re.search(r"(\d+)\s*Hz", rest)
            ch = next((n for word, n in _CHANNELS.items() if re.search(rf"\b{re.escape(word)}\b", rest)), 0)
            if not ch:
                cm = re.search(r"(\d+)\s*channels", rest)
                ch = int(cm.group(1)) if cm else 0
            info["audio"] = {"codec": rest.split(" ")[0].strip(","), "rate": int(hz.group(1)) if hz else 0,
                             "channels": ch, "bitrate_k": int(kbs.group(1)) if kbs else 0}
    return info


def probe(path: Path, ctx: Optional[Context] = None) -> dict:
    exe = engines.require("ffmpeg")
    rc, out, err = run_cmd([exe, "-hide_banner", "-i", path], ctx, timeout=60, err_lines=20000)
    if "Duration:" not in err and "Stream #" not in err:
        raise ConversionError(f"This file could not be read as media: {_tail(err)}")
    info = parse_probe(err)
    try:
        info["size"] = Path(path).stat().st_size
    except OSError:
        info["size"] = 0
    return info


def _tail(text: str, lines: int = 3) -> str:
    parts = [ln.strip() for ln in text.splitlines() if ln.strip()]
    return " | ".join(parts[-lines:]) or "unknown error"


@lru_cache(maxsize=4)
def _encoders_for(exe: str) -> frozenset:
    rc, out, _ = run_cmd([exe, "-hide_banner", "-encoders"], timeout=30)
    names = set()
    for line in out.splitlines():
        m = re.match(r"^\s[VAS][\w.]{5}\s+(\S+)", line)
        if m:
            names.add(m.group(1))
    return frozenset(names)


def _need(*encoders: str) -> None:
    have = _encoders_for(str(engines.require("ffmpeg")))
    missing = [e for e in encoders if e not in have]
    if missing:
        raise ConversionError("This FFmpeg build cannot encode " + ", ".join(missing)
                              + ". Reinstall ZAIDEX to restore the bundled FFmpeg.")


# ---------------------------------------------------------------------------- running
def _run_ffmpeg(args: list, ctx: Context, duration: float, lo: float = 0.0, hi: float = 1.0) -> None:
    exe = engines.require("ffmpeg")
    ctx.used("FFmpeg")

    def on_line(line: str) -> None:
        if duration and (line.startswith("out_time_us=") or line.startswith("out_time_ms=")):
            try:
                seconds = int(line.split("=", 1)[1]) / 1_000_000
            except ValueError:
                return
            ctx.progress(lo + (hi - lo) * min(1.0, seconds / duration), "Encoding")

    rc, _, err = run_cmd([exe, "-hide_banner", "-nostdin", "-y", *args, "-progress", "pipe:1", "-nostats"],
                         ctx, on_line=on_line)
    if rc != 0:
        raise ConversionError(f"FFmpeg could not process this file: {_tail(err)}")


def _meta_args(strip: bool, source_index: int = 0) -> list:
    if strip:
        return ["-map_metadata", "-1", "-map_chapters", "-1", "-fflags", "+bitexact",
                "-flags:v", "+bitexact", "-flags:a", "+bitexact"]
    return ["-map_metadata", str(source_index)]


# ------------------------------------------------------------------------------ trimming
def parse_time(text: str) -> Optional[float]:
    """'12.5', '01:30' or '00:01:30.5' -> seconds; '' -> None."""
    t = (text or "").strip()
    if not t:
        return None
    parts = t.split(":")
    if len(parts) > 3 or not all(re.fullmatch(r"\d+(\.\d+)?", p) for p in parts):
        raise ConversionError(f"Time '{t}' is not valid - use seconds (12.5), minutes:seconds (01:30) or hh:mm:ss (00:01:30.5)")
    return sum(float(p) * 60 ** i for i, p in enumerate(reversed(parts)))


def clock(seconds: float) -> str:
    s = max(0.0, seconds)
    return f"{int(s // 3600):02d}:{int(s % 3600 // 60):02d}:{s % 60:05.2f}"


def trim_plan(opts, info: dict, ctx: Context) -> tuple[list, float]:
    """FFmpeg output options for the chosen start/end and the length of the result in seconds."""
    start = parse_time(opts.trim_start) or 0.0
    end = parse_time(opts.trim_end)
    dur = info["duration"]
    if dur and start >= dur:
        raise ConversionError(f"The start time ({clock(start)}) is after the end of the file ({clock(dur)})")
    if end is not None and dur and end >= dur:
        ctx.warn(f"The end time is beyond the end of the file, so it was cut at {clock(dur)}")
        end = None
    if end is not None and end <= start:
        raise ConversionError("The end time must be later than the start time")
    args = (["-ss", f"{start:.3f}"] if start else []) + (["-to", f"{end:.3f}"] if end is not None else [])
    length = ((end if end is not None else dur) - start) if (dur or end is not None) else 0.0
    return args, max(0.0, length)


# ------------------------------------------------------------------------------ audio
MP3_RATES = [8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320]


def _snap_mp3(kbps: float) -> int:
    return max([r for r in MP3_RATES if r <= kbps] or [MP3_RATES[0]])


def _lower_rate(ext: str, kbps: int) -> int:
    if ext == "mp3":
        return max([r for r in MP3_RATES if r < kbps] or [MP3_RATES[0]])
    return max(6, int(kbps * 0.88))


def _check_audio_opts(opts) -> None:
    if opts.sample_rate and not 8000 <= opts.sample_rate <= 192000:
        raise ConversionError("Sample rate must be between 8000 and 192000 Hz")
    if opts.channels not in (0, 1, 2):
        raise ConversionError("Channels must be 1 (mono) or 2 (stereo)")
    if not 16 <= opts.audio_bitrate_k <= 512:
        raise ConversionError("Bitrate must be between 16 and 512 kbps")


def _audio_args(ext: str, bitrate_k: Optional[int], opts=None) -> list:
    args = list(AUDIO_OUT[ext])
    if ext in LOSSY_AUDIO and bitrate_k:
        if ext == "mp3":
            bitrate_k = _snap_mp3(bitrate_k)
            if bitrate_k <= 64:
                args += ["-ar", "22050"]
        args += ["-b:a", f"{int(bitrate_k)}k"]
        if bitrate_k <= 32:
            args += ["-ac", "1"]
    if opts is not None:                                   # the user's choices win over the automatic ones above
        if opts.sample_rate:
            args += ["-ar", str(int(opts.sample_rate))]
        if opts.channels:
            args += ["-ac", str(int(opts.channels))]
    return args


def _convert_audio(src: Path, ext: str, ctx: Context, info: dict) -> list[Path]:
    if not info["audio"]:
        raise ConversionError("This file has no audio track")
    _check_audio_opts(ctx.opts)
    out = ctx.path(f"result.{ext}")
    _need(AUDIO_OUT[ext][1])
    trim, length = trim_plan(ctx.opts, info, ctx)
    dur = length or info["duration"]
    bitrate = ctx.opts.audio_bitrate_k
    if ctx.opts.target_size:
        if ext not in LOSSY_AUDIO:
            raise ConversionError(f"A size limit needs a lossy format (MP3, M4A, OGG, OPUS) - not {ext.upper()}")
        if not dur:
            raise ConversionError("The duration of this file is unknown, so a size limit cannot be applied")
        bitrate = int(ctx.opts.target_size * 8 / dur * 0.96 / 1000)
        floor = {"mp3": 16, "opus": 6, "m4a": 16, "aac": 16, "ogg": 24, "wma": 32}[ext]
        if bitrate < floor:
            raise TargetUnreachable(f"{human_size(ctx.opts.target_size)} is too small for {dur:.0f} seconds of audio")
        bitrate = min(bitrate, 320)
    keep_cover = kind_of(src) == "audio" and ext in ("mp3", "m4a") and info["cover"] and not trim
    cover = ["-map", "0:v:0?", "-c:v", "copy", "-disposition:v:0", "attached_pic"] if keep_cover else []
    base = ["-i", src, *trim, "-map", "0:a:0"]
    meta = _meta_args(ctx.opts.strip_metadata)
    _run_ffmpeg([*base, *cover, *_audio_args(ext, bitrate, ctx.opts), *meta, out], ctx, dur)
    if ext == "mp3" and ctx.opts.target_size:
        bitrate = _snap_mp3(bitrate)
    for _ in range(6):
        if not ctx.opts.target_size or out.stat().st_size <= ctx.opts.target_size:
            break
        lowered = _lower_rate(ext, int(bitrate))
        if lowered >= bitrate:
            break
        bitrate = lowered
        _run_ffmpeg([*base, *_audio_args(ext, bitrate, ctx.opts), *meta, out], ctx, dur)
    if ctx.opts.target_size and out.stat().st_size > ctx.opts.target_size:
        raise TargetUnreachable("Could not reach the requested size")
    return [out]


# ------------------------------------------------------------------------------ video
def _crf(ext: str, opts, codec: str) -> int:
    base = {"high": 20, "balanced": 23, "small": 28}.get(opts.video_quality, opts.video_crf)
    if codec == "h265":
        return min(51, base + 5)
    if ext == "webm" or codec == "vp9":
        return min(63, base + 8)
    return base


def _pick_codec(ext: str, opts) -> str:
    codec = opts.video_codec
    if codec not in ("auto", "h264", "h265", "vp9"):
        raise ConversionError(f"Unknown video codec: {codec}")
    if codec == "auto":
        return "vp9" if ext == "webm" else "h264"
    if ext not in CODEC_CONTAINERS[codec]:
        names = ", ".join(e.upper() for e in sorted(CODEC_CONTAINERS[codec]))
        raise ConversionError(f"{codec.upper()} video can be stored in {names} - not in {ext.upper()}")
    return codec


def _video_codec_args(ext: str, opts, with_audio: bool = True) -> list:
    if ext in ("mp4", "mkv", "mov", "webm"):
        codec = _pick_codec(ext, opts)
        audio = ["-c:a", "libopus" if codec == "vp9" and ext == "webm" else "aac",
                 "-b:a", f"{min(opts.audio_bitrate_k, 192) if ext != 'webm' else 128}k"] if with_audio else ["-an"]
        if codec == "h264":
            _need("libx264", "aac")
            quality = ["-b:v", f"{opts.video_bitrate_k}k"] if opts.video_bitrate_k else ["-crf", str(_crf(ext, opts, codec))]
            return ["-c:v", "libx264", "-preset", "medium", *quality, "-pix_fmt", "yuv420p", *audio]
        if codec == "h265":
            _need("libx265", "aac")
            quality = ["-b:v", f"{opts.video_bitrate_k}k"] if opts.video_bitrate_k else ["-crf", str(_crf(ext, opts, codec))]
            return ["-c:v", "libx265", "-preset", "medium", *quality, "-pix_fmt", "yuv420p", "-tag:v", "hvc1", *audio]
        _need("libvpx-vp9", "libopus")
        quality = ["-b:v", f"{opts.video_bitrate_k}k"] if opts.video_bitrate_k else ["-crf", str(_crf(ext, opts, codec)), "-b:v", "0"]
        return ["-c:v", "libvpx-vp9", *quality, "-row-mt", "1", "-cpu-used", "4", "-pix_fmt", "yuv420p",
                *(["-c:a", "libopus", "-b:a", "128k"] if with_audio else ["-an"])]
    if ext == "avi":
        _need("mpeg4", "libmp3lame")
        return ["-c:v", "mpeg4", "-q:v", "3", "-pix_fmt", "yuv420p", "-c:a", "libmp3lame", "-b:a", "192k"]
    if ext == "wmv":
        _need("wmv2", "wmav2")
        return ["-c:v", "wmv2", "-q:v", "4", "-pix_fmt", "yuv420p", "-c:a", "wmav2", "-b:a", "160k"]
    if ext == "flv":
        _need("flv", "libmp3lame")
        return ["-c:v", "flv", "-q:v", "4", "-pix_fmt", "yuv420p", "-c:a", "libmp3lame", "-ar", "44100", "-b:a", "128k"]
    if ext == "mpg":
        _need("mpeg2video", "mp2")
        return ["-c:v", "mpeg2video", "-q:v", "4", "-pix_fmt", "yuv420p", "-c:a", "mp2", "-b:a", "192k"]
    raise ConversionError(f"Unsupported video format: {ext}")


def _video_filter(opts, source_height: int = 0, ctx: Optional[Context] = None) -> str:
    parts = []
    if opts.video_height:
        if not 120 <= opts.video_height <= 4320:
            raise ConversionError("Video height must be between 120 and 4320 pixels")
        parts.append(f"scale=-2:{int(opts.video_height)}:flags=lanczos")
        if ctx is not None and source_height and opts.video_height > source_height:
            ctx.warn(f"The video is {source_height}p, so {opts.video_height}p makes it bigger but cannot add detail "
                     "that was never recorded")
    else:
        parts.append("scale=trunc(iw/2)*2:trunc(ih/2)*2")
    if opts.video_fps:
        if not 1 <= opts.video_fps <= 120:
            raise ConversionError("Frames per second must be between 1 and 120")
        parts.append(f"fps={int(opts.video_fps)}")
    return ",".join(parts)


def _convert_gif(src: Path, ctx: Context, info: dict) -> list[Path]:
    o = ctx.opts
    if not 1 <= o.gif_fps <= 30:
        raise ConversionError("GIF frames per second must be between 1 and 30")
    if not 64 <= o.gif_width <= 1920:
        raise ConversionError("GIF width must be between 64 and 1920 pixels")
    trim, length = trim_plan(o, info, ctx)
    length = length or info["duration"]
    if length > 30:
        ctx.warn("Long clips make very large GIFs - consider trimming the clip or using WebM/MP4")
    out = ctx.path("result.gif")
    graph = (f"fps={int(o.gif_fps)},scale='min({int(o.gif_width)},iw)':-2:flags=lanczos,split[a][b];"
             f"[a]palettegen=stats_mode=diff[p];[b][p]paletteuse=dither=bayer:bayer_scale=5")
    _run_ffmpeg(["-i", src, *trim, "-an", "-vf", graph, "-loop", "0", out], ctx, length)
    return [out]


def _fps(video: dict) -> float:
    value = float(video.get("fps") or 25.0)
    return value if 1 <= value <= 120 else 25.0


def _pick_height(video_bps: float, width: int, height: int, fps: float, user_height: Optional[int]) -> int:
    """Largest standard height that still gets >= ~0.04 bits per pixel; 0 = keep the original."""
    if not width or not height:
        return user_height or 0
    ceiling = min(height, user_height) if user_height else height
    for h in sorted({ceiling, 1080, 720, 540, 480, 360, 288, 240, 180, 144}, reverse=True):
        if h > ceiling:
            continue
        w = width * h / height
        if video_bps / (w * h * fps) >= 0.04 or h == 144:
            return h if h != height else 0
    return 0


def _convert_video(src: Path, ext: str, ctx: Context, info: dict) -> list[Path]:
    if ext == "gif":
        return _convert_gif(src, ctx, info)
    _check_audio_opts(ctx.opts)
    out = ctx.path(f"result.{ext}")
    opts = ctx.opts
    vs = info["video"]
    trim, length = trim_plan(opts, info, ctx)
    dur = length or info["duration"]
    audio_user = (["-ar", str(int(opts.sample_rate))] if opts.sample_rate else []) + (["-ac", str(int(opts.channels))] if opts.channels else [])
    common = ["-i", src, *trim, "-map", "0:v:0", "-map", "0:a?", "-vf", _video_filter(opts, int(vs.get("height") or 0), ctx)]
    tail = _meta_args(opts.strip_metadata)
    if ext in ("mp4", "mov"):
        tail = ["-movflags", "+faststart", *tail]
    if not opts.target_size:
        _run_ffmpeg([*common, *_video_codec_args(ext, opts), *audio_user, *tail, out], ctx, dur)
        return [out]
    if ext not in SIZE_TARGET_VIDEO:
        raise ConversionError(f"A size limit is supported for MP4, MKV, MOV and WebM - not {ext.upper()}")
    if not dur:
        raise ConversionError("The duration of this file is unknown, so a size limit cannot be applied")
    total_bps = opts.target_size * 8 / dur * 0.93
    audio_bps = 0 if not info["audio"] else min(128_000, max(24_000, total_bps * 0.15))
    video_bps = total_bps - audio_bps
    if video_bps < 15_000:
        raise TargetUnreachable(f"{human_size(opts.target_size)} is too small for {dur:.0f} seconds of video")
    codec = "libvpx-vp9" if ext == "webm" else "libx264"
    acodec = "libopus" if ext == "webm" else "aac"
    _need(codec, acodec)
    log = str(ctx.path("pass"))
    width, height, fps = int(vs.get("width") or 0), int(vs.get("height") or 0), _fps(vs)
    for attempt in range(3):
        ctx.check()
        h = _pick_height(video_bps, width, height, fps, opts.video_height)
        if h and h != height:
            ctx.warn(f"Resolution reduced to {h}p to fit the size limit")
        vf = f"scale=-2:{h}:flags=lanczos" if h else _video_filter(opts)
        base = ["-i", src, *trim, "-map", "0:v:0", "-map", "0:a?", "-vf", vf, "-c:v", codec, "-b:v", str(int(video_bps)),
                "-pix_fmt", "yuv420p"]
        base += ["-preset", "medium"] if codec == "libx264" else ["-row-mt", "1", "-cpu-used", "4"]
        base += ["-passlogfile", log]
        lo = attempt / 3
        _run_ffmpeg([*base, "-pass", "1", "-an", "-f", "null", "-"], ctx, dur, lo, lo + 0.15)
        audio = ["-an"]
        if info["audio"]:
            audio = ["-c:a", acodec, "-b:a", str(int(audio_bps))] + (["-ac", "1"] if audio_bps < 48_000 else [])
        _run_ffmpeg([*base, "-pass", "2", *audio, *tail, out], ctx, dur, lo + 0.15, lo + 0.33)
        if out.stat().st_size <= opts.target_size:
            return [out]
        video_bps *= (opts.target_size / out.stat().st_size) * 0.92
        if video_bps < 15_000:
            break
    raise TargetUnreachable("Could not reach the requested size without destroying the video")


def _frame(src: Path, ext: str, ctx: Context, info: dict) -> list[Path]:
    if not info["video"]:
        raise ConversionError("This file has no video track")
    t = ctx.opts.frame_time
    if t is None:
        t = info["duration"] / 2 if info["duration"] else 0.0
    t = max(0.0, min(float(t), max(0.0, info["duration"] - 0.05))) if info["duration"] else max(0.0, float(t))
    out = ctx.path(f"result.{ext}")
    quality = ["-q:v", "2"] if ext == "jpg" else []
    _run_ffmpeg(["-ss", f"{t:.3f}", "-i", src, "-frames:v", "1", "-an", *quality, out], ctx, 0)
    if not out.exists():
        raise ConversionError("Could not capture a picture from this video")
    return [out]


def preview_frame(src: Path, seconds: Optional[float] = None, box: int = 420) -> bytes:
    """A still picture (PNG bytes) from the video, for the preview panel. It is a frame, not playback."""
    import tempfile
    exe = engines.require("ffmpeg")
    info = probe(src)
    if not info["video"]:
        raise ConversionError("This file has no video track")
    t = seconds if seconds is not None else (info["duration"] / 2 if info["duration"] else 0.0)
    with tempfile.TemporaryDirectory(prefix="zaidex-pv-") as tmp:
        out = Path(tmp) / "f.png"
        rc, _, err = run_cmd([exe, "-hide_banner", "-nostdin", "-y", "-ss", f"{max(0.0, t):.3f}", "-i", src, "-frames:v", "1",
                              "-vf", f"scale='min({box},iw)':-2", out], timeout=60)
        if rc != 0 or not out.exists():
            raise ConversionError(f"Could not read a picture from this video: {_tail(err)}")
        return out.read_bytes()


# ------------------------------------------------------------------- trim / merge actions
def trim(src: Path, ctx: Context) -> list[Path]:
    """Keep only the part between the start and end time. Re-encodes (frame-accurate) unless 'fast copy' is chosen."""
    info = probe(src, ctx)
    kind, ext = kind_of(src), canon(ext_of(src))
    o = ctx.opts
    if not (o.trim_start.strip() or o.trim_end.strip()):
        raise ConversionError("Enter a start time, an end time, or both")
    if kind == "audio" and not info["audio"] or kind == "video" and not info["video"]:
        raise ConversionError("This file has no playable track to cut")
    if o.trim_copy:
        args, length = trim_plan(o, info, ctx)
        start = parse_time(o.trim_start) or 0.0
        end = parse_time(o.trim_end)
        pre = (["-ss", f"{start:.3f}"] if start else []) + (["-to", f"{end:.3f}"] if end is not None else [])
        out = ctx.path(f"result.{ext}")
        _run_ffmpeg([*pre, "-i", src, "-map", "0", "-c", "copy", "-avoid_negative_ts", "make_zero", out], ctx, length)
        ctx.warn("Fast copy cuts at the nearest key frame, so the start can be a little earlier than requested")
        return [out]
    if kind == "audio":
        target = ext if ext in AUDIO_OUT else "mp3"
    else:
        target = ext if ext in VIDEO_OUT and ext != "gif" else "mp4"
    if target != ext:
        ctx.warn(f"The result was saved as {target.upper()} because {ext.upper()} cannot be cut directly")
    return (_convert_audio if kind == "audio" else _convert_video)(src, target, ctx, info)


def _check_same_kind(sources: list[Path], kind: str, infos: list) -> None:
    for s, i in zip(sources, infos):
        track = i["audio"] if kind == "audio" else i["video"]
        if not track:
            raise ConversionError(f"'{s.name}' has no {kind} track, so it cannot be joined")


def merge_audio(sources: list[Path], ext: str, ctx: Context) -> list[Path]:
    if len(sources) < 2:
        raise ConversionError("Choose at least two audio files to merge")
    ext = canon(ext or "mp3")
    if ext not in AUDIO_OUT:
        raise ConversionError(f"Cannot save audio as {ext.upper()}")
    _check_audio_opts(ctx.opts)
    infos = [probe(s, ctx) for s in sources]
    _check_same_kind(sources, "audio", infos)
    _need(AUDIO_OUT[ext][1])
    rate = ctx.opts.sample_rate or max(i["audio"]["rate"] or 44100 for i in infos)
    layout = "mono" if (ctx.opts.channels == 1 or (not ctx.opts.channels and all((i["audio"]["channels"] or 2) == 1 for i in infos))) else "stereo"
    inputs, filt = [], []
    for k, s in enumerate(sources):
        inputs += ["-i", s]
        filt.append(f"[{k}:a:0]aresample={rate},aformat=sample_fmts=fltp:channel_layouts={layout}[a{k}]")
    graph = ";".join(filt) + ";" + "".join(f"[a{k}]" for k in range(len(sources))) + f"concat=n={len(sources)}:v=0:a=1[out]"
    out = ctx.path(f"result.{ext}")
    total = sum(i["duration"] for i in infos)
    _run_ffmpeg([*inputs, "-filter_complex", graph, "-map", "[out]",
                 *_audio_args(ext, ctx.opts.audio_bitrate_k, ctx.opts.but(sample_rate=0, channels=0)),
                 *_meta_args(ctx.opts.strip_metadata, 0), out], ctx, total)
    if any(i["audio"]["rate"] and i["audio"]["rate"] != rate for i in infos):
        ctx.warn(f"Files with a different sample rate were converted to {rate} Hz before joining")
    return [out]


def merge_video(sources: list[Path], ext: str, ctx: Context) -> list[Path]:
    if len(sources) < 2:
        raise ConversionError("Choose at least two videos to merge")
    ext = canon(ext or "mp4")
    if ext not in SIZE_TARGET_VIDEO:
        raise ConversionError("Merged videos can be saved as MP4, MKV, MOV or WebM")
    if ctx.opts.target_size:
        raise ConversionError("A size limit is not available when merging - merge first, then use Make smaller")
    infos = [probe(s, ctx) for s in sources]
    _check_same_kind(sources, "video", infos)
    first = infos[0]["video"]
    W = (int(ctx.opts.video_height and first["width"] * ctx.opts.video_height / max(1, first["height"]) or first["width"]) // 2) * 2
    H = (int(ctx.opts.video_height or first["height"]) // 2) * 2
    fps = int(ctx.opts.video_fps or round(_fps(first)))
    inputs, filt, labels = [], [], []
    any_audio = any(i["audio"] for i in infos)
    for s in sources:
        inputs += ["-i", s]
    next_index = len(sources)
    for k, (s, info) in enumerate(zip(sources, infos)):
        filt.append(f"[{k}:v:0]scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2,"
                    f"setsar=1,fps={fps},format=yuv420p[v{k}]")
        if any_audio:
            if info["audio"]:
                filt.append(f"[{k}:a:0]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo[a{k}]")
            else:                                          # a clip without sound gets silence of the same length
                inputs += ["-f", "lavfi", "-t", f"{info['duration']:.3f}", "-i", "anullsrc=r=48000:cl=stereo"]
                filt.append(f"[{next_index}:a]aformat=sample_fmts=fltp:channel_layouts=stereo[a{k}]")
                next_index += 1
            labels.append(f"[v{k}][a{k}]")
        else:
            labels.append(f"[v{k}]")
    n = len(sources)
    graph = ";".join(filt) + ";" + "".join(labels) + f"concat=n={n}:v=1:a={1 if any_audio else 0}[v]" + ("[a]" if any_audio else "")
    out = ctx.path(f"result.{ext}")
    maps = ["-map", "[v]"] + (["-map", "[a]"] if any_audio else [])
    codec = _video_codec_args(ext, ctx.opts, with_audio=any_audio)
    tail = (["-movflags", "+faststart"] if ext in ("mp4", "mov") else []) + _meta_args(ctx.opts.strip_metadata, 0)
    _run_ffmpeg([*inputs, "-filter_complex", graph, *maps, *codec, *tail, out], ctx, sum(i["duration"] for i in infos))
    if any(i["video"]["width"] != first["width"] or i["video"]["height"] != first["height"] for i in infos):
        ctx.warn(f"Clips with a different size were fitted into {W}x{H} (the size of the first clip) with black bars")
    return [out]


# ------------------------------------------------------------------------------ entry points
def has_media_settings(o) -> bool:
    """True when the user asked for something that changes the encoding (so a same-format re-encode makes sense)."""
    return bool(o.video_fps or o.video_bitrate_k or o.video_codec != "auto" or o.video_quality or o.video_height
                or o.sample_rate or o.channels or o.audio_bitrate_k != 192 or o.target_size
                or o.trim_start.strip() or o.trim_end.strip())


def reencode(src: Path, ctx: Context) -> list[Path]:
    """Keep the format, change how it is encoded (codec, quality, bitrate, frame rate, size, sample rate, channels)."""
    if not has_media_settings(ctx.opts):
        raise ConversionError("Choose at least one setting to change: codec, quality, bitrate, frame rate, size, "
                              "sample rate or channels")
    kind, ext = kind_of(src), canon(ext_of(src))
    if kind == "audio":
        target = ext if ext in AUDIO_OUT else "mp3"
    else:
        target = ext if ext in VIDEO_OUT and ext != "gif" else "mp4"
    if target != ext:
        ctx.warn(f"The result was saved as {target.upper()} because {ext.upper()} cannot be written directly")
    return convert(src, target, ctx)


def convert(src: Path, ext: str, ctx: Context) -> list[Path]:
    ext = canon(ext)
    info = probe(src, ctx)
    ctx.progress(0.02, "Analysing")
    if ext in AUDIO_OUT:
        return _convert_audio(src, ext, ctx, info)
    if ext in FRAME_OUT:
        return _frame(src, ext, ctx, info)
    if ext in VIDEO_OUT:
        if not info["video"]:
            raise ConversionError("This file has no video track")
        return _convert_video(src, ext, ctx, info)
    raise ConversionError(f"Unsupported format: {ext}")


def compress(src: Path, ctx: Context) -> list[Path]:
    kind, ext = kind_of(src), canon(ext_of(src))
    if kind == "video":
        target_ext = ext if ext in SIZE_TARGET_VIDEO else "mp4"
        opts = ctx.opts if (ctx.opts.target_size or ctx.opts.video_quality) else ctx.opts.but(video_crf=max(ctx.opts.video_crf, 28))
    else:
        target_ext = ext if ext in LOSSY_AUDIO else "mp3"
        opts = ctx.opts.but(audio_bitrate_k=min(ctx.opts.audio_bitrate_k, 128))
    ctx.opts = opts
    return convert(src, target_ext, ctx)


def strip_metadata(src: Path, ctx: Context) -> list[Path]:
    info = probe(src, ctx)
    ext = canon(ext_of(src))
    for key in info["tags"]:
        ctx.note("metadata_removed", f"tag:{key}")
    out = ctx.path(f"result.{ext}")
    _run_ffmpeg(["-i", src, "-map", "0", "-c", "copy", *_meta_args(True), out], ctx, info["duration"])
    return [out]
