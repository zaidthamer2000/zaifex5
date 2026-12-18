"""What the user is offered for the selected files - pure logic (no Qt), so it can be tested anywhere."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Sequence

from ..formats import kind_of
from ..i18n import action_label

CATEGORY_ICON = {"image": "🖼", "document": "📄", "video": "🎬", "audio": "🎵", "tool": "✨"}
IMAGE_EXT = {"jpg", "png", "webp", "avif", "gif", "ico", "tiff", "bmp", "heic"}
DOC_EXT = {"pdf", "docx", "odt", "html", "md", "txt", "epub", "xlsx", "csv"}
VIDEO_EXT = {"mp4", "mkv", "mov", "webm", "avi", "wmv", "flv", "mpg"}
AUDIO_EXT = {"mp3", "m4a", "aac", "ogg", "opus", "wav", "flac", "wma", "aiff"}

POPULAR = {
    "image": ["jpg", "png", "webp", "pdf", "avif", "gif", "ico", "tiff", "bmp"],
    "video": ["mp4", "mp3", "gif", "webm", "mkv", "mov", "jpg", "png", "m4a", "wav", "avi", "wmv", "flv", "mpg"],
    "audio": ["mp3", "mp4", "wav", "m4a", "flac", "ogg", "opus", "webm", "aac", "wma", "aiff", "mkv", "mov"],
    "pdf": ["docx", "jpg", "png", "txt", "md", "html", "epub", "odt", "webp", "tiff"],
    "document": ["pdf", "docx", "html", "md", "txt", "epub", "odt"],
    "sheet": ["pdf", "xlsx", "csv", "docx", "html", "md"],
    "slides": ["pdf", "png", "docx", "md", "html", "txt", "odt"],
}
TOOL_ORDER = ["compress", "strip_metadata", "ocr", "transcribe", "remove_bg", "upscale", "pdf_merge",
              "images_to_pdf", "image_edit", "image_thumb", "pdf_split", "pdf_extract", "pdf_delete", "pdf_rotate",
              "pdf_watermark", "pdf_sign", "pdf_numbers", "pdf_protect", "pdf_unlock", "pdf_images", "trim",
              "reencode", "audio_merge", "video_merge", "extract", "archive"]
TARGET_ORDER = ["txt", "docx", "pdf", "srt", "vtt", "zip", "tar.gz", "tar", "7z", "mp3", "m4a", "wav", "flac", "ogg", "opus",
                "mp4", "mkv", "mov", "webm"]
TOOL_ICON = {"compress": "🗜", "strip_metadata": "🧹", "ocr": "🔎", "transcribe": "🎙", "remove_bg": "✂",
             "upscale": "🔍", "pdf_merge": "🧩", "images_to_pdf": "📑", "pdf_split": "✂", "pdf_extract": "📃",
             "pdf_rotate": "🔄", "pdf_unlock": "🔓", "extract": "📂", "archive": "📦", "image_edit": "🎨",
             "image_thumb": "🔳", "pdf_delete": "🗑", "pdf_watermark": "💧", "pdf_sign": "✒", "pdf_numbers": "🔢",
             "pdf_protect": "🔒", "pdf_images": "🖼", "trim": "✂", "reencode": "🎚", "audio_merge": "🧩",
             "video_merge": "🧩"}


@dataclass(frozen=True)
class Choice:
    action: str
    target: Optional[str]
    label: str
    icon: str
    cat: str                  # image | document | video | audio | tool  (drives the colour)
    section: str              # convert | tools

    @property
    def key(self) -> tuple:
        return (self.action, self.target)

    @property
    def text(self) -> str:
        return f"{self.icon}  {self.label}"


def category_of_ext(ext: str) -> str:
    if ext in VIDEO_EXT:
        return "video"
    if ext in AUDIO_EXT:
        return "audio"
    if ext in IMAGE_EXT:
        return "image"
    return "document"


def _rank(kind: str, ext: str) -> int:
    order = POPULAR.get(kind, [])
    return order.index(ext) if ext in order else len(order) + 1


def build_choices(offers: Sequence, files: Sequence, lang: str = "en", include_archive: bool = False) -> list[Choice]:
    """Available choices only - anything that cannot work is simply not shown."""
    kind = kind_of(files[0]) if files else "unknown"
    converts, tools = [], []
    for o in offers:
        if not o.available:
            continue
        if o.action == "convert":
            ext = o.target or ""
            cat = category_of_ext(ext)
            label = ext.upper()
            if kind == "video" and ext in ("jpg", "png"):
                label = f"{ext.upper()} · " + ("صورة من الفيديو" if lang == "ar" else "picture from video")
                cat = "image"
            elif kind == "video" and ext in AUDIO_EXT:
                label = f"{ext.upper()} · " + ("صوت فقط" if lang == "ar" else "audio only")
            converts.append((_rank(kind, ext), ext, Choice("convert", ext, label, CATEGORY_ICON[cat], cat, "convert")))
        else:
            if o.action == "archive" and len(files) < 2 and not include_archive:   # zipping one file is rarely wanted
                continue
            name = action_label(lang, o.action)
            label = f"{name} → {o.target.upper()}" if o.target else name
            tools.append((TOOL_ORDER.index(o.action) if o.action in TOOL_ORDER else 99,
                          TARGET_ORDER.index(o.target) if o.target in TARGET_ORDER else 50,
                          Choice(o.action, o.target, label, TOOL_ICON.get(o.action, "✨"), "tool", "tools")))
    converts.sort(key=lambda t: (t[0], t[1]))
    tools.sort(key=lambda t: (t[0], t[1]))
    return [c for *_, c in converts] + [c for *_, c in tools]


LOSSY = {"jpg", "webp", "avif", "heic"}


LOSSY_SOUND = {"mp3", "m4a", "aac", "ogg", "opus", "wma"}
_WM = {"wm_text", "wm_image", "wm_opacity", "wm_position", "wm_size", "wm_angle"}
_SOUND = {"sample_rate", "channels"}
_PICTURE_STREAM = {"video_height", "video_fps", "video_codec", "video_quality", "video_bitrate_k"}


def relevant_controls(action: Optional[str], target: Optional[str], kind: str) -> set[str]:
    """Which settings make sense for the chosen action. Everything else is hidden - and NOT read."""
    if action is None:
        return set()
    t = target or ""
    if action == "compress":
        return {"image": {"quality", "limit", "max_side", "strip"},
                "pdf": {"limit", "password", "strip", "compress_level"},
                "video": {"limit", "video_height", "video_quality", "strip"},
                "audio": {"limit", "strip"}}.get(kind, {"limit"})
    if action == "convert":
        if kind == "image":
            ctl = {"max_side", "strip"}
            if t not in ("gif", "ico", "bmp", "tiff"):
                ctl.add("limit")
            if t in LOSSY or t == "pdf":
                ctl.add("quality")
            if t in ("jpg", "bmp", "pdf"):
                ctl.add("background")
            return ctl
        if kind == "pdf":
            ctl = {"password"}
            if t in ("jpg", "png", "webp", "tiff"):
                ctl |= {"pages", "quality"} if t in LOSSY else {"pages"}
            return ctl
        if kind in ("audio", "video") and t in AUDIO_EXT:
            ctl = _SOUND | {"strip"}
            if t in LOSSY_SOUND:
                ctl |= {"limit", "audio_bitrate_k"}
            return ctl | ({"trim_start", "trim_end"} if kind == "video" else set())
        if kind == "video":
            if t in ("jpg", "png"):
                return {"frame_time"}
            if t == "gif":
                return {"gif_fps", "gif_width", "trim_start", "trim_end"}
            ctl = _PICTURE_STREAM | _SOUND | {"strip", "audio_bitrate_k"}
            return ctl | ({"limit"} if t in ("mp4", "mkv", "mov", "webm") else set())
        return set()
    if action == "reencode":
        sound = _SOUND | {"audio_bitrate_k"}
        return sound | (_PICTURE_STREAM if kind == "video" else set())
    if action == "archive":
        return {"new_password", "new_password2"} if t == "7z" else set()
    return {
        "strip_metadata": {"password"} if kind == "pdf" else set(),
        "ocr": {"ocr", "pages", "password"},
        "upscale": {"scale"},
        "image_edit": _WM | {"resize_mode", "resize_w", "resize_h", "resize_pct", "keep_aspect", "crop_ratio",
                             "crop_spec", "rotate", "flip", "background", "quality", "strip"},
        "image_thumb": {"thumb_size"},
        "pdf_extract": {"pages", "password"},
        "pdf_delete": {"pages", "password"},
        "pdf_rotate": {"pages", "angle", "password"},
        "pdf_split": {"pages", "password"},
        "pdf_images": {"pages", "password"},
        "pdf_watermark": _WM | {"pages", "password"},
        "pdf_sign": {"sig_text", "sig_image", "sig_position", "sig_size", "pages", "password"},
        "pdf_numbers": {"pn_position", "pn_start", "pn_format", "pages", "password"},
        "pdf_protect": {"new_password", "new_password2", "password"},
        "pdf_unlock": {"password"},
        "pdf_merge": {"password"},
        "extract": {"password"},
        "trim": {"trim_start", "trim_end"} | ({"trim_copy"} if kind == "video" else set()),
        "audio_merge": _SOUND | ({"audio_bitrate_k"} if t in LOSSY_SOUND else set()),
        "video_merge": {"video_height", "video_fps"},
    }.get(action, set())


def summary(action: Optional[str], target: Optional[str], count: int, lang: str = "en") -> str:
    """'Convert 3 files to PDF' - the text of the big button."""
    if action is None:
        return "اختر ما تريد" if lang == "ar" else "Choose what you want"
    name = action_label(lang, action)
    if lang == "ar":
        what = f"{name} {target.upper()}" if target and action == "convert" else name
        return f"{what} ({count})"
    if action == "convert" and target:
        return f"Convert {count} file{'s' if count != 1 else ''} to {target.upper()}"
    return f"{name} · {count} file{'s' if count != 1 else ''}"
