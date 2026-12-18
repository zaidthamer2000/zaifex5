"""Settings fields of the newer tools, in one table so the window stays small.

A field's key is the name of the Options attribute it sets. Which fields are shown is decided by
choices.relevant_controls(), and the window reads ONLY the shown ones - a hidden value never reaches a job.
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QHBoxLayout, QLineEdit, QPushButton, QSpinBox,
                               QWidget)


def _choice(*items):
    return ("choice", items)


def _same(*values):
    """Choices whose text is the value itself (0 = keep)."""
    return ("choice", tuple((v, str(v), str(v)) if v else (v, "Keep", "كما هو") for v in values))


_PICTURE = "Images (*.png *.jpg *.jpeg *.webp *.bmp *.tif *.tiff);;All files (*)"
_CORNERS = (("center", "Centre", "الوسط"), ("tl", "Top left", "أعلى اليسار"), ("tr", "Top right", "أعلى اليمين"),
            ("bl", "Bottom left", "أسفل اليسار"), ("br", "Bottom right", "أسفل اليمين"),
            ("tile", "Repeated", "متكررة"))
_NUMBER_AT = (("bottom-center", "Bottom centre", "أسفل الوسط"), ("bottom-left", "Bottom left", "أسفل اليسار"),
              ("bottom-right", "Bottom right", "أسفل اليمين"), ("top-center", "Top centre", "أعلى الوسط"),
              ("top-left", "Top left", "أعلى اليسار"), ("top-right", "Top right", "أعلى اليمين"))

# key, English, Arabic, (type, ...)
FIELDS = (
    ("resize_mode", "Resize", "تغيير المقاس", _choice(("none", "No", "لا"), ("size", "To a size", "إلى مقاس"),
                                                       ("percent", "By percent", "بالنسبة المئوية"))),
    ("resize_w", "Width (px, 0 = auto)", "العرض (0 = تلقائي)", ("int", 0, 40000, 0)),
    ("resize_h", "Height (px, 0 = auto)", "الارتفاع (0 = تلقائي)", ("int", 0, 40000, 0)),
    ("resize_pct", "Percent", "النسبة المئوية", ("int", 1, 1000, 100)),
    ("keep_aspect", "Keep proportions", "الحفاظ على التناسب", ("check", True)),
    ("crop_ratio", "Crop to shape", "قص بنسبة", _choice(("", "No", "لا"), *[(r, r, r) for r in
                                                        ("1:1", "4:3", "3:2", "16:9", "9:16", "3:4", "2:3")])),
    ("crop_spec", "Crop area x,y,w,h", "منطقة القص x,y,w,h", ("text",)),
    ("rotate", "Rotate", "تدوير", _choice((0, "0°", "0°"), (90, "90°", "90°"), (180, "180°", "180°"),
                                          (270, "270°", "270°"))),
    ("flip", "Flip", "قلب", _choice(("", "No", "لا"), ("h", "Horizontal", "أفقي"), ("v", "Vertical", "عمودي"),
                                    ("hv", "Both", "كلاهما"))),
    ("thumb_size", "Longest side (px, 0 = 256)", "أطول ضلع (0 = 256)", ("int", 0, 4000, 0)),
    ("background", "Fill for transparency", "لون خلفية الشفافية", ("text", "#FFFFFF")),
    ("wm_text", "Watermark text", "نص العلامة المائية", ("text",)),
    ("wm_image", "Watermark picture", "صورة العلامة المائية", ("file", _PICTURE)),
    ("wm_opacity", "Opacity %", "العتامة %", ("int", 1, 100, 35)),
    ("wm_position", "Watermark position", "موضع العلامة", _choice(*_CORNERS)),
    ("wm_size", "Watermark size %", "حجم العلامة %", ("int", 5, 100, 40)),
    ("wm_angle", "Watermark angle", "زاوية العلامة", ("int", -180, 180, 0)),
    ("sig_text", "Name to sign with", "الاسم للتوقيع", ("text",)),
    ("sig_image", "Signature picture", "صورة التوقيع", ("file", _PICTURE)),
    ("sig_position", "Signature position", "موضع التوقيع", _choice(
        ("bottom-right", "Bottom right", "أسفل اليمين"), ("bottom-left", "Bottom left", "أسفل اليسار"),
        ("bottom-center", "Bottom centre", "أسفل الوسط"), ("top-right", "Top right", "أعلى اليمين"),
        ("top-left", "Top left", "أعلى اليسار"))),
    ("sig_size", "Signature size %", "حجم التوقيع %", ("int", 5, 60, 22)),
    ("pn_position", "Number position", "موضع الرقم", _choice(*_NUMBER_AT)),
    ("pn_start", "First number", "أول رقم", ("int", 0, 100000, 1)),
    ("pn_format", "Format ({n}, {total})", "الشكل ({n} و{total})", ("text", "{n}")),
    ("compress_level", "Compression", "مستوى الضغط", _choice(("", "Automatic", "تلقائي"), ("light", "Light", "خفيف"),
                                                             ("balanced", "Balanced", "متوازن"),
                                                             ("strong", "Strong", "قوي"))),
    ("new_password", "New password", "كلمة السر الجديدة", ("secret",)),
    ("new_password2", "Repeat new password", "أعد كتابتها", ("secret",)),
    ("trim_start", "Start (seconds or 0:00)", "البداية (ثوانٍ أو 0:00)", ("text",)),
    ("trim_end", "End (empty = the end)", "النهاية (فارغ = الآخر)", ("text",)),
    ("trim_copy", "Fast cut without re-encoding (cuts on key frames)", "قص سريع دون إعادة ترميز", ("check", False)),
    ("video_codec", "Video codec", "ترميز الفيديو", _choice(("auto", "Automatic", "تلقائي"), ("h264", "H.264", "H.264"),
                                                            ("h265", "H.265", "H.265"), ("vp9", "VP9", "VP9"))),
    ("video_quality", "Video quality", "جودة الفيديو", _choice(("", "Default", "الافتراضي"), ("high", "High", "عالية"),
                                                               ("balanced", "Balanced", "متوازنة"),
                                                               ("small", "Small file", "ملف صغير"))),
    ("video_bitrate_k", "Video kbit/s (0 = by quality)", "معدل الفيديو (0 = حسب الجودة)", ("int", 0, 100000, 0)),
    ("video_fps", "Frames per second (0 = keep)", "الإطارات بالثانية (0 = كما هي)", ("int", 0, 120, 0)),
    ("audio_bitrate_k", "Audio kbit/s", "معدل الصوت", ("int", 16, 512, 192)),
    ("sample_rate", "Sample rate (Hz)", "معدل العينة", _same(0, 22050, 44100, 48000)),
    ("channels", "Channels", "القنوات", _choice((0, "Keep", "كما هي"), (1, "Mono", "أحادي"), (2, "Stereo", "ستيريو"))),
    ("gif_fps", "GIF frames per second", "إطارات GIF بالثانية", ("int", 1, 30, 12)),
    ("gif_width", "GIF width (px)", "عرض GIF", ("int", 64, 1920, 480)),
)

SECRETS = ("new_password", "new_password2")


class Field:
    def __init__(self, parent, key: str, en: str, ar: str, spec: tuple):
        self.key, self.en, self.ar, self.type = key, en, ar, spec[0]
        self.path = None
        self.values: list = []
        self._items: tuple = ()
        if self.type == "choice":
            self._items = spec[1]
            self.values = [v for v, _en, _ar in self._items]
            self.input = self.widget = QComboBox()
            self.relabel("en")
        elif self.type == "int":
            self.input = self.widget = QSpinBox()
            self.input.setRange(spec[1], spec[2])
            self.input.setValue(spec[3])
        elif self.type == "check":
            self.input = self.widget = QCheckBox(en)
            self.input.setChecked(spec[1])
        elif self.type == "file":
            self.widget, self.input, clear = QWidget(), QPushButton("…"), QPushButton("✕")
            clear.setObjectName("Remove")
            row = QHBoxLayout(self.widget)
            row.setContentsMargins(0, 0, 0, 0)
            row.addWidget(self.input, 1)
            row.addWidget(clear)
            self.input.clicked.connect(lambda *_: self.browse(parent, spec[1]))
            clear.clicked.connect(lambda *_: self.set_path(None))
        else:
            self.input = self.widget = QLineEdit()
            if self.type == "secret":
                self.input.setEchoMode(QLineEdit.Password)
            elif len(spec) > 1:
                self.input.setText(spec[1])

    def browse(self, parent, file_filter: str) -> None:
        name, _ = QFileDialog.getOpenFileName(parent, self.en, "", file_filter)
        if name:
            self.set_path(Path(name))

    def set_path(self, path) -> None:
        self.path = path
        self.input.setText(path.name if path else "…")

    def relabel(self, lang: str) -> str:
        """Translate the choices (keeping the selection) and return the field's label."""
        if self.type == "choice":
            current = max(0, self.input.currentIndex())
            self.input.blockSignals(True)
            self.input.clear()
            for _value, en, ar in self._items:
                self.input.addItem(ar if lang == "ar" else en)
            self.input.setCurrentIndex(current)
            self.input.blockSignals(False)
        elif self.type == "check":
            self.input.setText(self.ar if lang == "ar" else self.en)
        return self.ar if lang == "ar" else self.en

    def value(self):
        """The value for Options, or None to keep the default."""
        if self.type == "choice":
            i = self.input.currentIndex()
            return self.values[i] if 0 <= i < len(self.values) else None
        if self.type == "int":
            return self.input.value()
        if self.type == "check":
            return self.input.isChecked()
        if self.type == "file":
            return self.path
        text = self.input.text()
        if self.type == "secret":
            return text or None
        return text.strip() or None


def build(parent) -> dict:
    return {key: Field(parent, key, en, ar, spec) for key, en, ar, spec in FIELDS}
