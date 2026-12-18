"""The ZAIDEX window: sidebar, pages and effects. All real work happens in zaidex.core; this file only shows it."""
from __future__ import annotations

import html
import json
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Optional

from PySide6.QtCore import (QEasingCurve, QObject, QPropertyAnimation, QRunnable, QSettings, QSize, Qt, QThread,
                            QThreadPool, QTimer, QUrl, Signal)
from PySide6.QtGui import QDesktopServices, QGuiApplication, QIcon, QImageReader, QKeySequence, QPixmap, QShortcut
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QBoxLayout, QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog,
                               QFormLayout, QFrame, QGraphicsOpacityEffect, QGridLayout, QHBoxLayout, QHeaderView, QInputDialog,
                               QLabel, QLineEdit, QMainWindow, QMessageBox, QProgressBar, QPushButton, QScrollArea,
                               QSlider, QSpinBox, QStackedWidget, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from .. import __version__, branding, core, engines, formats, history, info, presets
from ..convert import av, images, ocr
from ..formats import kind_of
from ..i18n import action_label, tr
from ..model import Options
from ..util import IS_WINDOWS, data_dir, human_size
from . import choices as ch
from . import fields as flds
from .batch_page import BatchPage
from .ocr_page import OcrPage
from .pdf_page import PdfPage
from .speech_page import SpeechPage
from . import sections as sec
from . import theme as themes
from .widgets import (MOTION, AmbientBackground, DropOverlay, Effects, GlowOverlay, HoverFrame, LogoMark, ToastManager,
                      icon_pixmap, logo_pixmap, passthrough, qicon, spaced)

SERVER_NAME = "ZaidexSingleInstance-v1"
MAX_DROPPED = 5000
PAGE_HOME, PAGE_WORK, PAGE_RESULTS, PAGE_CATEGORY, PAGE_HISTORY, PAGE_SETTINGS, PAGE_ABOUT, PAGE_BATCH, PAGE_OCR, PAGE_SPEECH, PAGE_PDF = range(11)
SIDEBAR_WIDE, SIDEBAR_COMPACT = 252, 74

EXTRA_TEXT = {
    "en": {"quick": "QUICK TOOLS", "recent": "RECENT OPERATIONS", "no_recent": "Nothing yet - finished jobs will appear here.",
           "paste": "Tip: Ctrl+V pastes files or a copied picture", "convert_to": "CONVERT TO", "tools": "TOOLS",
           "settings": "SETTINGS", "presets": "QUICK PRESETS", "add_more": "＋ Add more", "clear_all": "Clear all",
           "convert_more": "Convert more", "open": "Open", "no_common": "No common actions for these files.",
           "unsupported": "Not supported: {name}. {hint}", "height": "Video size", "orig": "Original",
           "frame_at": "At second (0 = middle)",
           "scale": "Enlarge ×", "files_ready": "{n} file(s) ready", "working": "Working…", "all_done": "All done",
           "some_failed": "{n} failed", "saved": "Saved {s} in total", "keep_folder": "Save next to the originals",
           "ready": "Ready", "missing_c": "Missing", "lang_dl": "Download OCR language", "none": "— none —",
           "private": "Everything runs on this computer. Your files never leave it.", "add_folder": "Add a folder…",
           "unavailable": "Not available here: {why}", "reduce_motion": "Reduce motion & effects",
           "reduce_hint": "Turns off the moving background, the cursor glow and animations. Conversions are never affected.",
           "theme": "Theme", "theme_auto": "Automatic", "theme_dark": "Dark", "theme_light": "Light", "effects": "EFFECTS",
           "components": "COMPONENTS", "drop_to_add": "Drop to add files", "job_running": "A conversion is running…",
           "tool_not_for_files": "That tool does not apply to these files.", "continue": "Continue with {n} file(s)  →",
           "developer": "Developer", "contact": "CONTACT", "opens_browser": "Opens in your browser", "about_line":
           "Open-source, offline file converter. No uploads, no accounts.", "version": "Version", "ago_now": "just now",
           "ago_min": "{n} min ago", "ago_hour": "{n} h ago", "ago_day": "{n} d ago", "folder_batch": "Whole folders are added with all the files inside.",
           "done_toast": "{n} file(s) converted", "undo_done": "Undone", "files_added": "{n} file(s) added",
           "lang": "Language", "shell": "Explorer", "browse": "Browse…",
           "effects_paused": "Effects were paused to keep ZAIDEX fast. You can switch them off for good in Settings."},
    "ar": {"quick": "أدوات سريعة", "recent": "آخر العمليات", "no_recent": "لا شيء بعد - ستظهر عملياتك المنتهية هنا.",
           "paste": "نصيحة: Ctrl+V للصق ملفات أو صورة منسوخة", "convert_to": "حوّل إلى", "tools": "أدوات",
           "settings": "الإعدادات", "presets": "إعدادات جاهزة", "add_more": "＋ إضافة المزيد", "clear_all": "مسح الكل",
           "convert_more": "تحويل المزيد", "open": "فتح", "no_common": "لا توجد إجراءات مشتركة لهذه الملفات.",
           "unsupported": "غير مدعوم: {name}. {hint}", "height": "حجم الفيديو", "orig": "الأصلي",
           "frame_at": "عند الثانية (0 = المنتصف)",
           "scale": "تكبير ×", "files_ready": "{n} ملف جاهز", "working": "جارٍ العمل…", "all_done": "تم كل شيء",
           "some_failed": "فشل {n}", "saved": "تم توفير {s} إجمالًا", "keep_folder": "الحفظ بجانب الأصل",
           "ready": "جاهز", "missing_c": "ناقص", "lang_dl": "تنزيل لغة التعرّف على النص", "none": "— بلا —",
           "private": "كل شيء يعمل على جهازك. ملفاتك لا تغادره أبدًا.", "add_folder": "إضافة مجلد…",
           "unavailable": "غير متاح هنا: {why}", "reduce_motion": "تقليل الحركة والمؤثرات",
           "reduce_hint": "يوقف الخلفية المتحركة وتوهّج المؤشر والحركات. لا تتأثر التحويلات أبدًا.",
           "theme": "المظهر", "theme_auto": "تلقائي", "theme_dark": "داكن", "theme_light": "فاتح", "effects": "المؤثرات",
           "components": "المكوّنات", "drop_to_add": "أفلت لإضافة الملفات", "job_running": "هناك تحويل قيد العمل…",
           "tool_not_for_files": "هذه الأداة لا تناسب هذه الملفات.", "continue": "المتابعة مع {n} ملف  →",
           "developer": "المطوّر", "contact": "تواصل", "opens_browser": "يفتح في المتصفح", "about_line":
           "محوّل ملفات مفتوح المصدر يعمل دون إنترنت. بلا رفع ولا حسابات.", "version": "الإصدار", "ago_now": "الآن",
           "ago_min": "قبل {n} دقيقة", "ago_hour": "قبل {n} ساعة", "ago_day": "قبل {n} يوم", "folder_batch": "تُضاف المجلدات بكل ما فيها من ملفات.",
           "done_toast": "تم تحويل {n} ملف", "undo_done": "تم التراجع", "files_added": "تمت إضافة {n} ملف",
           "lang": "اللغة", "shell": "مستكشف ويندوز", "browse": "استعراض…",
           "effects_paused": "أوقفتُ المؤثرات للحفاظ على سرعة ZAIDEX. يمكنك إيقافها نهائيًا من الإعدادات."},
}


EXTRA_TEXT["en"].update({
    "if_exists": "If the file exists", "ex_rename": "Keep both", "ex_skip": "Skip", "ex_replace": "Replace",
    "replace_q": "Existing results with the same name will be overwritten. Your original files are never replaced, "
                 "but Undo cannot bring an overwritten file back.\n\nContinue?",
    "pw_mismatch": "The two new passwords are not the same.", "total_size": "Total size: {a} → {b}  ({p}%)",
    "file_info": "File information", "file_pw": "Password of this file:", "open_queue": "Open the batch queue",
    "need_heif": "{name}: HEIC needs an optional package - pip install pillow-heif"})
EXTRA_TEXT["ar"].update({
    "if_exists": "إذا كان الملف موجودًا", "ex_rename": "الاحتفاظ بالاثنين", "ex_skip": "تخطٍّ", "ex_replace": "استبدال",
    "replace_q": "سيُكتب فوق النتائج الموجودة بالاسم نفسه. ملفاتك الأصلية لا تُستبدل أبدًا، لكن «التراجع» لا يستعيد "
                 "ملفًا كُتب فوقه.\n\nمتابعة؟",
    "pw_mismatch": "كلمتا السر الجديدتان غير متطابقتين.", "total_size": "الحجم الكلي: {a} ← {b}  ({p}%)",
    "file_info": "معلومات الملف", "file_pw": "كلمة سر هذا الملف:", "open_queue": "فتح قائمة الدفعات",
    "need_heif": "{name}: صيغة HEIC تحتاج حزمة اختيارية - pip install pillow-heif"})


EXTRA_TEXT["en"].update({"studio_pdf": "✦ PDF Studio", "studio_ocr": "✦ OCR Studio", "studio_speech": "✦ Speech Studio"})
EXTRA_TEXT["ar"].update({"studio_pdf": "✦ استوديو PDF", "studio_ocr": "✦ استوديو OCR", "studio_speech": "✦ استوديو الكلام"})
STUDIOS_OF = {"home": ("pdf", "ocr", "speech"), "pdf": ("pdf", "ocr"), "documents": ("ocr",), "image": ("ocr",),
              "audio": ("speech",), "video": ("speech",), "speech": ("speech", "ocr")}


def X(lang: str, key: str, **kw) -> str:
    text = EXTRA_TEXT.get(lang, EXTRA_TEXT["en"]).get(key) or EXTRA_TEXT["en"].get(key, key)
    return text.format(**kw) if kw else text


def expand_paths(paths) -> list[Path]:
    """Files stay, folders are replaced by the files inside them."""
    out: list[Path] = []
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            for f in sorted(p.rglob("*")):
                if f.is_file() and not f.name.startswith("."):
                    out.append(f)
                    if len(out) >= MAX_DROPPED:
                        return out
        elif p.exists():
            out.append(p)
    return out


def repolish(widget) -> None:
    widget.style().unpolish(widget)
    widget.style().polish(widget)


def clear_layout(layout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        w = item.widget()
        if w is not None:
            w.setParent(None)
            w.deleteLater()


def reveal(path: Path) -> None:
    path = Path(path)
    if IS_WINDOWS:
        subprocess.Popen(["explorer", "/select,", str(path)])
    else:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path if path.is_dir() else path.parent)))


def open_path(path: Path) -> None:
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))


def open_url(url: str) -> None:
    QDesktopServices.openUrl(QUrl(url))


def friendly_label(label: str, lang: str) -> str:
    """'convert -> pdf + strip_metadata' -> 'Convert → PDF + Remove hidden data'."""
    out = []
    for part in label.split(" + "):
        action, _, target = part.partition(" -> ")
        name = action_label(lang, action.strip())
        out.append(f"{name} → {target.strip().upper()}" if target else name)
    return " + ".join(out)


def ago(ts: float, lang: str, now: Optional[float] = None) -> str:
    secs = max(0, int((now if now is not None else time.time()) - ts))
    if secs < 60:
        return X(lang, "ago_now")
    if secs < 3600:
        return X(lang, "ago_min", n=secs // 60)
    if secs < 86400:
        return X(lang, "ago_hour", n=secs // 3600)
    if secs < 86400 * 7:
        return X(lang, "ago_day", n=secs // 86400)
    return time.strftime("%Y-%m-%d", time.localtime(ts))


# ------------------------------------------------------------------------------------ workers
class BatchWorker(QThread):
    progress = Signal(int, int, float, str)
    one_done = Signal(int, object)
    all_done = Signal(object)

    def __init__(self, files, steps, opts, parent=None):
        super().__init__(parent)
        self.files, self.steps, self.opts = list(files), list(steps), opts
        self.cancel = threading.Event()

    def run(self):
        results = []
        try:
            results = core.run_batch(self.files, self.steps, self.opts, cancel=self.cancel,
                                     progress=lambda i, n, f, m: self.progress.emit(i, n, f, m),
                                     on_result=lambda i, r: self.one_done.emit(i, r))
        finally:
            self.all_done.emit(results)


class DownloadWorker(QThread):
    done = Signal(bool, str)

    def __init__(self, codes, quality="best", parent=None):
        super().__init__(parent)
        self.codes, self.quality = list(codes), quality

    def run(self):
        try:
            for code in self.codes:
                ocr.download_language(code, self.quality)
            self.done.emit(True, "")
        except Exception as exc:
            self.done.emit(False, str(exc))


class _EstimateSignals(QObject):
    ready = Signal(int, object)


class _Estimate(QRunnable):
    def __init__(self, token, path, fmt, opts, signals):
        super().__init__()
        self.token, self.path, self.fmt, self.opts, self.signals = token, path, fmt, opts, signals

    def run(self):
        try:
            if self.fmt is None:                     # video: one still frame, not playback
                data = {"png": av.preview_frame(self.path, self.opts.frame_time, box=260), "bytes": None}
            else:
                data = images.preview(self.path, self.fmt, self.opts, box=260)
            self.signals.ready.emit(self.token, data)
        except Exception:
            self.signals.ready.emit(self.token, None)


# ------------------------------------------------------------------------------------ widgets
def icon_hex(icon: str) -> str:
    pal = themes.palette()
    return {"image": pal["cyan"], "documents": pal["blue_l"], "pdf": pal["blue_l"], "video": pal["purple_l"],
            "film": pal["purple_l"], "audio": pal["audio"], "speech": pal["audio"], "batch": pal["purple_l"],
            "archive": pal["cyan"], "shrink": pal["cyan"], "clean": pal["cyan"], "scan": pal["blue_l"],
            "utilities": pal["purple_l"]}.get(icon, pal["purple_l"])


class DropZone(QFrame):
    dropped = Signal(list)
    clicked = Signal()

    def __init__(self, compact: bool = False):
        super().__init__()
        self.setObjectName("DropZone")
        self.setAcceptDrops(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(120 if compact else 210)
        lay = QVBoxLayout(self)
        lay.setAlignment(Qt.AlignCenter)
        lay.setSpacing(6)
        self.icon = QLabel()
        self.icon.setAlignment(Qt.AlignCenter)
        self.title = QLabel()
        self.title.setObjectName("H2")
        self.title.setAlignment(Qt.AlignCenter)
        self.sub = QLabel()
        self.sub.setObjectName("Muted")
        self.sub.setAlignment(Qt.AlignCenter)
        for w in (self.icon, self.title, self.sub):
            lay.addWidget(w)
        self._compact = compact
        self.refresh_icon()

    def refresh_icon(self):
        self.icon.setPixmap(icon_pixmap("drop", themes.palette()["cyan"], 36 if self._compact else 52))

    def _hover(self, on: bool) -> None:
        self.setProperty("hover", "true" if on else "false")
        repolish(self)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
            self._hover(True)

    def dragLeaveEvent(self, e):
        self._hover(False)

    def dropEvent(self, e):
        self._hover(False)
        self.dropped.emit([u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()])

    def mousePressEvent(self, e):
        self.clicked.emit()


class ToolCard(HoverFrame):
    """A shortcut to something the engine really does. Unavailable tools say why instead of pretending."""

    def __init__(self, tool: sec.Tool, lang: str):
        super().__init__(radius=16.0)
        self.tool, self.lang = tool, lang
        self.setMinimumHeight(86)
        row = QHBoxLayout(self)
        row.setContentsMargins(16, 14, 16, 14)
        row.setSpacing(14)
        self.icon = QLabel()
        self.icon.setFixedSize(34, 34)
        col = QVBoxLayout()
        col.setSpacing(1)
        self.title = QLabel()
        self.title.setObjectName("H2")
        self.title.setStyleSheet("font-size: 11.5pt;")
        self.sub = QLabel()
        self.sub.setObjectName("Muted")
        self.sub.setWordWrap(True)
        col.addWidget(self.title)
        col.addWidget(self.sub)
        row.addWidget(self.icon)
        row.addLayout(col, 1)
        passthrough(self.icon, self.title, self.sub)
        self.state, self.why = sec.tool_state(tool)
        self.apply_language(lang)

    def apply_language(self, lang: str) -> None:
        self.lang = lang
        i = 1 if lang == "ar" else 0
        self.title.setText(self.tool.title[i])
        if self.state == "ready":
            self.sub.setText(self.tool.sub[i])
            self.setToolTip(self.tool.sub[i])
        else:
            msg = X(lang, "unavailable", why=self.why)
            self.sub.setText(msg)
            self.setToolTip(msg)
        self.setEnabled(self.state == "ready")
        self.refresh_icon()

    def refresh_icon(self) -> None:
        color = icon_hex(self.tool.icon) if self.state == "ready" else themes.palette()["muted"]
        self.icon.setPixmap(icon_pixmap(self.tool.icon if self.tool.icon in sec_icons() else "arrow", color, 30))

    def refresh_state(self) -> None:
        self.state, self.why = sec.tool_state(self.tool)
        self.apply_language(self.lang)


def sec_icons():
    return branding.ICONS


class FileCard(QFrame):
    def __init__(self, path: Path, on_remove, on_info):
        super().__init__()
        self.setObjectName("FileCard")
        row = QHBoxLayout(self)
        row.setContentsMargins(10, 8, 8, 8)
        thumb = QLabel()
        thumb.setFixedSize(52, 52)
        thumb.setAlignment(Qt.AlignCenter)
        pix = thumbnail(path)
        kind = kind_of(path)
        if pix is not None:
            thumb.setPixmap(pix)
        else:
            icon = {"image": "image", "video": "video", "audio": "audio", "pdf": "pdf", "document": "documents",
                    "sheet": "documents", "slides": "documents", "archive": "archive"}.get(kind, "documents")
            thumb.setPixmap(icon_pixmap(icon, icon_hex(icon), 30))
        col = QVBoxLayout()
        col.setSpacing(0)
        name = QLabel(path.name)
        name.setToolTip(str(path))
        try:
            name.setText(name.fontMetrics().elidedText(path.name, Qt.ElideMiddle, 250))
        except Exception:
            pass
        try:
            size = human_size(path.stat().st_size)
        except OSError:
            size = ""
        meta = QLabel(f"{path.suffix.upper().lstrip('.')} · {size}")
        meta.setObjectName("Muted")
        col.addWidget(name)
        col.addWidget(meta)
        rm = QPushButton("✕")
        rm.setObjectName("Remove")
        rm.clicked.connect(lambda *_: on_remove(path))
        row.addWidget(thumb)
        row.addLayout(col, 1)
        about = QPushButton("ℹ")
        about.setObjectName("Ghost")
        about.clicked.connect(lambda *_: on_info(path))
        if kind in ("video", "audio"):
            play = QPushButton("▶")
            play.setObjectName("Ghost")
            play.clicked.connect(lambda *_: open_path(path))
            row.addWidget(play)
        row.addWidget(about)
        row.addWidget(rm)


def thumbnail(path: Path, side: int = 52) -> Optional[object]:
    if kind_of(path) != "image":
        return None
    try:
        reader = QImageReader(str(path))
        reader.setAutoTransform(True)
        size = reader.size()
        if not size.isValid():
            return None
        size.scale(side * 2, side * 2, Qt.KeepAspectRatioByExpanding)
        reader.setScaledSize(size)
        img = reader.read()
        if img.isNull():
            return None
        return QPixmap.fromImage(img).scaled(side, side, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
    except Exception:
        return None


def _bytes_of(path: Path) -> int:
    if path.is_dir():
        return sum(f.stat().st_size for f in path.rglob("*") if f.is_file())
    return path.stat().st_size if path.exists() else 0


class ResultCard(QFrame):
    def __init__(self, title: str, lang: str):
        super().__init__()
        self.setObjectName("ResultCard")
        self.lang = lang
        self.result = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        top = QHBoxLayout()
        self.title = QLabel(title)
        self.title.setObjectName("H2")
        self.title.setStyleSheet("font-size: 11.5pt;")
        self.status = QLabel(tr(lang, "waiting"))
        self.status.setObjectName("Muted")
        top.addWidget(self.title, 1)
        top.addWidget(self.status)
        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setValue(0)
        self.bar.setTextVisible(False)
        self.detail = QLabel("")
        self.detail.setObjectName("Muted")
        self.detail.setWordWrap(True)
        self.buttons = QHBoxLayout()
        self.b_open = QPushButton(X(lang, "open"))
        self.b_show = QPushButton(tr(lang, "open_folder"))
        self.b_undo = QPushButton(tr(lang, "undo"))
        self.b_report = QPushButton(tr(lang, "report"))
        for b in (self.b_open, self.b_show, self.b_undo, self.b_report):
            b.setVisible(False)
            self.buttons.addWidget(b)
        self.buttons.addStretch(1)
        lay.addLayout(top)
        lay.addWidget(self.bar)
        lay.addWidget(self.detail)
        lay.addLayout(self.buttons)

    def set_progress(self, frac: float, msg: str) -> None:
        self.bar.setValue(int(frac * 100))
        self.status.setText(msg or tr(self.lang, "working"))

    def set_result(self, r) -> None:
        self.result = r
        lang = self.lang
        if r.ok:
            self.bar.setValue(100)
            self.status.setText("✓ " + tr(lang, "done"))
            self.status.setObjectName("Good")
            before = sum(s.stat().st_size for s in r.sources if s.exists() and s.is_file())
            outs = list(r.outputs)
            after = sum(o.stat().st_size if o.is_file() else sum(f.stat().st_size for f in o.rglob("*") if f.is_file())
                        for o in outs if o.exists())
            names = ", ".join(o.name for o in outs[:3]) + (" …" if len(outs) > 3 else "")
            delta = ""
            if before and after:
                pct = round((after - before) / before * 100)
                delta = f"   {human_size(before)} → {human_size(after)}  ({pct:+d}%)"
            note = ("\n⚠ " + r.warnings[0]) if r.warnings else ""
            self.detail.setText(f"{names}{delta}{note}")
            for b in (self.b_open, self.b_show, self.b_undo, self.b_report):
                b.setVisible(True)
        else:
            self.bar.setValue(0)
            self.status.setText("✕ " + tr(lang, "failed"))
            self.status.setObjectName("Bad")
            self.detail.setText(r.error or "")
            self.b_report.setVisible(False)
        repolish(self.status)


class RecentRow(HoverFrame):
    def __init__(self, job: dict, lang: str):
        super().__init__(radius=12.0)
        self.job = job
        self.setMinimumHeight(54)
        row = QHBoxLayout(self)
        row.setContentsMargins(14, 8, 14, 8)
        pal = themes.palette()
        state = "undone" if job.get("undone") else ("ok" if job.get("ok") else "failed")
        glyph, col = {"ok": ("check", pal["good"]), "failed": ("warning", pal["bad"]), "undone": ("arrow", pal["muted"])}[state]
        icon = QLabel()
        icon.setPixmap(icon_pixmap(glyph, col, 22))
        text = QVBoxLayout()
        text.setSpacing(0)
        title = QLabel(friendly_label(job["label"], lang))
        names = ", ".join(Path(s).name for s in job["sources"])[:70]
        sub = QLabel(names)
        sub.setObjectName("Muted")
        text.addWidget(title)
        text.addWidget(sub)
        when = QLabel(ago(job["ts"], lang))
        when.setObjectName("Muted")
        row.addWidget(icon)
        row.addLayout(text, 1)
        row.addWidget(when)
        passthrough(icon, title, sub, when)


# ------------------------------------------------------------------------------------ window
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.settings = QSettings("ZAIDEX", "ZAIDEX")
        self.lang = str(self.settings.value("lang", "en"))
        self.theme_pref = str(self.settings.value("theme", "dark"))
        self.reduce_motion = str(self.settings.value("reduce_motion", "false")).lower() in ("true", "1")
        self.current_section = "home"
        self.current_theme = "dark"
        self.files: list[Path] = []
        self.offers: list = []
        self.choices: list = []
        self.chip_buttons: dict = {}
        self.selected: Optional[tuple] = None
        self.pending_quick: Optional[tuple] = None
        self.out_dir: Optional[Path] = None
        self.worker: Optional[BatchWorker] = None
        self.dl_worker: Optional[DownloadWorker] = None
        self.cards: list = []
        self.home_cards: list = []
        self.cat_cards: list = []
        self.hist_ids: list = []
        self.compact = False
        self.est_token = 0
        self.est_signals = _EstimateSignals()
        self.est_signals.ready.connect(self._estimate_ready)
        self.est_timer = QTimer(self)
        self.est_timer.setSingleShot(True)
        self.est_timer.timeout.connect(self._run_estimate)
        self.add_timer = QTimer(self)
        self.add_timer.setSingleShot(True)
        self.add_timer.timeout.connect(self._flush_pending)
        self.pending: list[str] = []
        self.setAcceptDrops(True)
        self.resize(1240, 800)
        self.setMinimumSize(760, 560)
        self.setWindowTitle(branding.APP_NAME)
        self.setWindowIcon(QIcon(logo_pixmap(128)))
        self._build()
        self._shortcuts()
        self.apply_theme()
        self.retranslate()
        self.effects.set_reduced(self.reduce_motion)
        self.navigate("home", animate=False)
        self._on_resize()

    # ------------------------------------------------------------------------------ build
    def _build(self):
        self.root = AmbientBackground()
        self.setCentralWidget(self.root)
        outer = QHBoxLayout(self.root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(self._build_sidebar())
        content = QWidget()
        cl = QVBoxLayout(content)
        cl.setContentsMargins(30, 24, 30, 22)
        self.stack = QStackedWidget()
        cl.addWidget(self.stack)
        outer.addWidget(content, 1)
        for page in (self._build_home(), self._build_work(), self._build_results(), self._build_category(),
                     self._build_history(), self._build_settings(), self._build_about(), BatchPage(self)):
            self.stack.addWidget(page)
        self.batch_page = page
        self.studios = {"ocr": OcrPage(self), "speech": SpeechPage(self), "pdf": PdfPage(self)}
        for studio in self.studios.values():         # PAGE_OCR, PAGE_SPEECH, PAGE_PDF
            self.stack.addWidget(studio)
        self.glow = GlowOverlay(self.root)
        self.drop_overlay = DropOverlay(self.root)
        self.toasts = ToastManager(self.root)
        self.effects = Effects(self, self.root, self.glow)
        self.effects.on_overload = lambda: self.toasts.show("info", X(self.lang, "effects_paused"), 8000)

    def _build_sidebar(self) -> QWidget:
        self.sidebar = QFrame()
        self.sidebar.setObjectName("Sidebar")
        self.sidebar.setFixedWidth(SIDEBAR_WIDE)
        lay = QVBoxLayout(self.sidebar)
        lay.setContentsMargins(14, 20, 14, 14)
        lay.setSpacing(3)
        head = QHBoxLayout()
        head.setSpacing(12)
        self.side_logo = LogoMark(40)
        self.brand = QLabel(branding.APP_NAME)
        self.brand.setObjectName("H2")
        spaced(self.brand, 3.5)
        head.addWidget(self.side_logo)
        head.addWidget(self.brand, 1)
        lay.addLayout(head)
        lay.addSpacing(16)
        self.nav: dict = {}
        for sid in sec.NAV_ORDER:
            if sid == "history":
                lay.addStretch(1)
            btn = QPushButton()
            btn.setObjectName("NavItem")
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setIconSize(QSize(20, 20))
            btn.clicked.connect(lambda _=False, s=sid: self.navigate(s))
            lay.addWidget(btn)
            self.nav[sid] = btn
        lay.addSpacing(10)
        self.credit = QLabel(branding.CREDIT)
        self.credit.setObjectName("Tagline")
        spaced(self.credit, 1.6)
        self.credit.setAlignment(Qt.AlignCenter)
        self.version_label = QLabel(f"v{__version__}")
        self.version_label.setObjectName("Muted")
        self.version_label.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.credit)
        lay.addWidget(self.version_label)
        return self.sidebar

    def _scroller(self):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        inner = QWidget()
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(0, 0, 8, 0)
        lay.setSpacing(16)
        scroll.setWidget(inner)
        return scroll, lay

    def _continue_button(self) -> QPushButton:
        b = QPushButton()
        b.setVisible(False)
        b.clicked.connect(lambda *_: self.go(PAGE_WORK))
        return b

    def _build_home(self) -> QWidget:
        scroll, lay = self._scroller()
        hero = QHBoxLayout()
        hero.setSpacing(18)
        hero.addStretch(1)
        hero.addWidget(LogoMark(76))
        col = QVBoxLayout()
        col.setSpacing(2)
        self.wordmark = QLabel(branding.APP_NAME)
        self.wordmark.setObjectName("Wordmark")
        spaced(self.wordmark, 9)
        self.tagline = QLabel(branding.TAGLINE)
        self.tagline.setObjectName("Tagline")
        spaced(self.tagline, 3.4)
        col.addWidget(self.wordmark)
        col.addWidget(self.tagline)
        hero.addLayout(col)
        hero.addStretch(1)
        lay.addLayout(hero)
        self.home_continue = self._continue_button()
        lay.addWidget(self.home_continue)
        self.drop = DropZone()
        self.drop.dropped.connect(self.add_paths)
        self.drop.clicked.connect(lambda: self.pick_files())
        lay.addWidget(self.drop)
        self.tip = QLabel()
        self.tip.setObjectName("Muted")
        self.tip.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.tip)
        _bar, self.home_studio_buttons = self._studio_bar(lay)
        self.quick_title = QLabel()
        self.quick_title.setObjectName("Section")
        lay.addWidget(self.quick_title)
        self.home_grid = QGridLayout()
        self.home_grid.setSpacing(12)
        for tid in sec.HOME_TOOLS:
            card = ToolCard(sec.TOOLS_BY_ID[tid], self.lang)
            card.clicked.connect(lambda t=sec.TOOLS_BY_ID[tid]: self.use_tool(t))
            self.home_cards.append(card)
        lay.addLayout(self.home_grid)
        self.recent_title = QLabel()
        self.recent_title.setObjectName("Section")
        lay.addWidget(self.recent_title)
        self.recent_box = QVBoxLayout()
        self.recent_box.setSpacing(8)
        lay.addLayout(self.recent_box)
        lay.addStretch(1)
        return scroll

    def _build_category(self) -> QWidget:
        scroll, lay = self._scroller()
        head = QHBoxLayout()
        head.setSpacing(14)
        self.cat_icon = QLabel()
        self.cat_title = QLabel()
        self.cat_title.setObjectName("H1")
        head.addWidget(self.cat_icon)
        head.addWidget(self.cat_title, 1)
        lay.addLayout(head)
        self.cat_desc = QLabel()
        self.cat_desc.setObjectName("Muted")
        self.cat_desc.setWordWrap(True)
        lay.addWidget(self.cat_desc)
        self.cat_continue = self._continue_button()
        lay.addWidget(self.cat_continue)
        self.cat_extra = QWidget()
        er = QHBoxLayout(self.cat_extra)
        er.setContentsMargins(0, 0, 0, 0)
        self.btn_cat_files = QPushButton()
        self.btn_cat_files.clicked.connect(lambda *_: self.pick_files())
        self.btn_cat_folder = QPushButton()
        self.btn_cat_folder.clicked.connect(lambda *_: self.pick_folder())
        self.cat_folder_note = QLabel()
        self.cat_folder_note.setObjectName("Muted")
        er.addWidget(self.btn_cat_files)
        er.addWidget(self.btn_cat_folder)
        self.btn_queue = QPushButton()
        self.btn_queue.setObjectName("Primary")
        self.btn_queue.clicked.connect(lambda *_: self.go(PAGE_BATCH))
        er.addWidget(self.btn_queue)
        er.addWidget(self.cat_folder_note, 1)
        lay.addWidget(self.cat_extra)
        self.cat_studios, self.cat_studio_buttons = self._studio_bar(lay)
        self.cat_drop = DropZone(compact=True)
        self.cat_drop.dropped.connect(self.add_paths)
        self.cat_drop.clicked.connect(lambda: self.pick_files())
        lay.addWidget(self.cat_drop)
        self.cat_tools_title = QLabel()
        self.cat_tools_title.setObjectName("Section")
        lay.addWidget(self.cat_tools_title)
        self.cat_grid = QGridLayout()
        self.cat_grid.setSpacing(12)
        lay.addLayout(self.cat_grid)
        lay.addStretch(1)
        return scroll

    def _build_work(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setSpacing(12)
        top = QHBoxLayout()
        self.count_label = QLabel()
        self.count_label.setObjectName("H2")
        self.btn_add = QPushButton()
        self.btn_add.clicked.connect(lambda *_: self.pick_files())
        self.btn_clear = QPushButton()
        self.btn_clear.setObjectName("Ghost")
        self.btn_clear.clicked.connect(lambda *_: self.clear_files())
        top.addWidget(self.count_label, 1)
        top.addWidget(self.btn_add)
        top.addWidget(self.btn_clear)
        lay.addLayout(top)
        self.body = QHBoxLayout()
        self.body.setSpacing(16)
        left = QFrame()
        left.setObjectName("Card")
        ll = QVBoxLayout(left)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        inner = QWidget()
        self.files_layout = QVBoxLayout(inner)
        self.files_layout.setSpacing(8)
        self.files_layout.addStretch(1)
        scroll.setWidget(inner)
        ll.addWidget(scroll)
        self.body.addWidget(left, 4)
        right = QFrame()
        right.setObjectName("Card")
        rl = QVBoxLayout(right)
        rs = QScrollArea()
        rs.setWidgetResizable(True)
        rs.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        rin = QWidget()
        col = QVBoxLayout(rin)
        col.setSpacing(10)
        self.sec_presets = QLabel()
        self.sec_presets.setObjectName("Section")
        self.preset_box = QComboBox()
        self.preset_box.currentIndexChanged.connect(self._preset_changed)
        self.preset_note = QLabel()
        self.preset_note.setObjectName("Muted")
        self.preset_note.setWordWrap(True)
        self.sec_convert = QLabel()
        self.sec_convert.setObjectName("Section")
        self.grid_convert = QGridLayout()
        self.grid_convert.setSpacing(8)
        self.sec_tools = QLabel()
        self.sec_tools.setObjectName("Section")
        self.grid_tools = QGridLayout()
        self.grid_tools.setSpacing(8)
        self.sec_settings = QLabel()
        self.sec_settings.setObjectName("Section")
        self.settings_box = QWidget()
        self.form = QFormLayout(self.settings_box)
        self.form.setContentsMargins(0, 0, 0, 0)
        self.form.setSpacing(8)
        self._build_controls()
        self.no_common = QLabel()
        self.no_common.setObjectName("Muted")
        self.no_common.setWordWrap(True)
        self.no_common.setVisible(False)
        for w in (self.sec_presets, self.preset_box, self.preset_note, self.sec_convert):
            col.addWidget(w)
        col.addLayout(self.grid_convert)
        col.addWidget(self.sec_tools)
        col.addLayout(self.grid_tools)
        col.addWidget(self.no_common)
        col.addWidget(self.sec_settings)
        col.addWidget(self.settings_box)
        col.addStretch(1)
        rs.setWidget(rin)
        rl.addWidget(rs)
        self.body.addWidget(right, 6)
        lay.addLayout(self.body, 1)
        orow = QHBoxLayout()
        self.out_label = QLabel()
        self.out_label.setObjectName("Muted")
        self.out_btn = QPushButton()
        self.out_btn.clicked.connect(lambda *_: self.pick_out_dir())
        self.out_reset = QPushButton("✕")
        self.out_reset.setObjectName("Remove")
        self.out_reset.clicked.connect(lambda *_: self.reset_out_dir())
        orow.addWidget(self.out_label, 1)
        orow.addWidget(self.out_btn)
        orow.addWidget(self.out_reset)
        self.exists_label = QLabel()
        self.exists_label.setObjectName("Muted")
        self.exists_box = QComboBox()
        self.exists_box.addItems(["rename", "skip", "replace"])
        orow.addWidget(self.exists_label)
        orow.addWidget(self.exists_box)
        lay.addLayout(orow)
        self.btn_start = QPushButton()
        self.btn_start.setObjectName("Primary")
        self.btn_start.setCursor(Qt.PointingHandCursor)
        self.btn_start.clicked.connect(lambda *_: self.start())
        lay.addWidget(self.btn_start)
        return page

    def _build_controls(self):
        self.quality = QSlider(Qt.Horizontal)
        self.quality.setRange(1, 100)
        self.quality.setValue(85)
        self.quality_val = QLabel("85")
        self.quality.valueChanged.connect(lambda v: (self.quality_val.setText(str(v)), self._schedule_estimate()))
        qrow = QHBoxLayout()
        qrow.addWidget(self.quality, 1)
        qrow.addWidget(self.quality_val)
        self.quality_w = QWidget()
        self.quality_w.setLayout(qrow)
        self.limit_check = QCheckBox()
        self.limit_value = QDoubleSpinBox()
        self.limit_value.setRange(0.05, 100000)
        self.limit_value.setValue(2.0)
        self.limit_unit = QComboBox()
        self.limit_unit.addItems(["KB", "MB"])
        self.limit_unit.setCurrentIndex(1)
        lrow = QHBoxLayout()
        for w in (self.limit_check, self.limit_value, self.limit_unit):
            lrow.addWidget(w)
        self.limit_w = QWidget()
        self.limit_w.setLayout(lrow)
        for sig in (self.limit_check.toggled, self.limit_value.valueChanged, self.limit_unit.currentIndexChanged):
            sig.connect(self._schedule_estimate)
        self.max_side = QSpinBox()
        self.max_side.setRange(0, 20000)
        self.max_side.setSpecialValueText("—")
        self.max_side.setSuffix(" px")
        self.max_side.valueChanged.connect(self._schedule_estimate)
        self.strip_check = QCheckBox()
        self.strip_check.toggled.connect(self._schedule_estimate)
        self.pages = QLineEdit()
        self.pages.setPlaceholderText("1-3, 5")
        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.Password)
        self.ocr_langs = QComboBox()
        self.ocr_langs.setEditable(True)
        self.ocr_langs.addItems(["ara+eng", "eng", "ara", "fas+eng", "fra+eng", "deu+eng", "tur+eng"])
        self.angle = QComboBox()
        self.angle.addItems(["90", "180", "270"])
        self.scale = QComboBox()
        self.scale.addItems(["2", "3", "4"])
        self.video_height = QComboBox()
        self.video_height_values = [0, 2160, 1080, 720, 480, 360]
        self.frame_time = QDoubleSpinBox()
        self.frame_time.setRange(0, 100000)
        self.frame_time.setValue(0)
        self.estimate_label = QLabel()
        self.estimate_label.setObjectName("Badge")
        self.estimate_label.setVisible(False)
        self.rows, self.row_labels = {}, {}
        for key, widget in (("quality", self.quality_w), ("limit", self.limit_w), ("max_side", self.max_side),
                            ("strip", self.strip_check), ("pages", self.pages), ("password", self.password),
                            ("ocr", self.ocr_langs), ("angle", self.angle), ("scale", self.scale),
                            ("video_height", self.video_height),
                            ("frame_time", self.frame_time)):
            self._add_row(key, widget, key == "strip")
        self.fields = flds.build(self)
        for key, field in self.fields.items():
            self._add_row(key, field.widget, field.type == "check")
        self.preview_label = QLabel()
        self.preview_label.setAlignment(Qt.AlignCenter)
        self.preview_label.setVisible(False)
        self.form.addRow(self.estimate_label)
        self.form.addRow(self.preview_label)

    def _studio_bar(self, layout, names=("pdf", "ocr", "speech")):
        """A row of buttons that open the studios; returns (the row's widget, {name: button})."""
        bar, buttons = QWidget(), {}
        row = QHBoxLayout(bar)
        row.setContentsMargins(0, 0, 0, 0)
        for name in names:
            b = QPushButton()
            b.setObjectName("Primary")
            b.clicked.connect(lambda *_, n=name: self.open_studio(n))
            row.addWidget(b)
            buttons[name] = b
        row.addStretch(1)
        layout.addWidget(bar)
        return bar, buttons

    def open_studio(self, name: str):
        self.go({"ocr": PAGE_OCR, "speech": PAGE_SPEECH, "pdf": PAGE_PDF}[name])

    def current_studio(self):
        index = self.stack.currentIndex() - PAGE_OCR
        return list(self.studios.values())[index] if 0 <= index < len(self.studios) else None

    def _add_row(self, key, widget, own_label: bool):
        label = QLabel()
        label.setObjectName("Muted")
        self.row_labels[key] = label
        self.rows[key] = widget
        if own_label:
            self.form.addRow(widget)
        else:
            self.form.addRow(label, widget)

    def _build_results(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setSpacing(12)
        self.res_title = QLabel()
        self.res_title.setObjectName("H1")
        self.res_sub = QLabel()
        self.res_sub.setObjectName("Muted")
        lay.addWidget(self.res_title)
        lay.addWidget(self.res_sub)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        inner = QWidget()
        self.results_layout = QVBoxLayout(inner)
        self.results_layout.setSpacing(10)
        self.results_layout.addStretch(1)
        scroll.setWidget(inner)
        lay.addWidget(scroll, 1)
        row = QHBoxLayout()
        self.btn_cancel = QPushButton()
        self.btn_cancel.clicked.connect(lambda *_: self.cancel())
        self.btn_folder = QPushButton()
        self.btn_folder.clicked.connect(lambda *_: self._open_first_folder())
        self.btn_more = QPushButton()
        self.btn_more.setObjectName("Primary")
        self.btn_more.clicked.connect(lambda *_: self.reset())
        row.addWidget(self.btn_cancel)
        row.addWidget(self.btn_folder)
        row.addStretch(1)
        row.addWidget(self.btn_more)
        lay.addLayout(row)
        return page

    def _build_history(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setSpacing(12)
        self.hist_title = QLabel()
        self.hist_title.setObjectName("H1")
        self.hist_sub = QLabel()
        self.hist_sub.setObjectName("Muted")
        lay.addWidget(self.hist_title)
        lay.addWidget(self.hist_sub)
        self.hist = QTableWidget(0, 4)
        self.hist.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.hist.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.hist.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.hist.verticalHeader().setVisible(False)
        lay.addWidget(self.hist, 1)
        row = QHBoxLayout()
        self.h_undo, self.h_report = QPushButton(), QPushButton()
        self.h_undo.clicked.connect(lambda *_: self._undo_selected_history())
        self.h_report.clicked.connect(lambda *_: self._report_selected_history())
        row.addWidget(self.h_undo)
        row.addWidget(self.h_report)
        row.addStretch(1)
        lay.addLayout(row)
        return page

    def _build_settings(self) -> QWidget:
        scroll, lay = self._scroller()
        self.set_title = QLabel()
        self.set_title.setObjectName("H1")
        lay.addWidget(self.set_title)
        card = QFrame()
        card.setObjectName("Card")
        form = QFormLayout(card)
        form.setContentsMargins(20, 18, 20, 18)
        form.setSpacing(12)
        self.lang_box = QComboBox()
        self.lang_box.addItem("English", "en")
        self.lang_box.addItem("العربية", "ar")
        self.lang_box.setCurrentIndex(1 if self.lang == "ar" else 0)
        self.theme_box = QComboBox()
        for key in ("auto", "dark", "light"):
            self.theme_box.addItem(key, key)
        self.theme_box.setCurrentIndex(["auto", "dark", "light"].index(self.theme_pref) if self.theme_pref in ("auto", "dark", "light") else 1)
        self.motion_check = QCheckBox()
        self.motion_check.setChecked(self.reduce_motion)
        self.motion_hint = QLabel()
        self.motion_hint.setObjectName("Muted")
        self.motion_hint.setWordWrap(True)
        self.lbl_lang, self.lbl_theme = QLabel(), QLabel()
        form.addRow(self.lbl_lang, self.lang_box)
        form.addRow(self.lbl_theme, self.theme_box)
        form.addRow(self.motion_check)
        form.addRow(self.motion_hint)
        self.lang_box.currentIndexChanged.connect(lambda *_: self._set_language(self.lang_box.currentData()))
        self.theme_box.currentIndexChanged.connect(lambda *_: self._set_theme(self.theme_box.currentData()))
        self.motion_check.toggled.connect(lambda on: self._set_reduce_motion(bool(on)))
        lay.addWidget(card)
        self.comp_title = QLabel()
        self.comp_title.setObjectName("Section")
        lay.addWidget(self.comp_title)
        self.comp = QTableWidget(0, 3)
        self.comp.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.comp.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.comp.verticalHeader().setVisible(False)
        self.comp.setMinimumHeight(260)
        lay.addWidget(self.comp)
        dl = QHBoxLayout()
        self.dl_box = QComboBox()
        for code, name in ocr.LANGUAGES.items():
            self.dl_box.addItem(f"{name} ({code})", code)
        self.dl_btn = QPushButton()
        self.dl_btn.clicked.connect(lambda *_: self._download_language(self.dl_box.currentData(), self.dl_status))
        self.dl_status = QLabel("")
        for w in (self.dl_box, self.dl_btn, self.dl_status):
            dl.addWidget(w)
        lay.addLayout(dl)
        sh = QHBoxLayout()
        self.shell_on, self.shell_off = QPushButton(), QPushButton()
        self.shell_on.setEnabled(IS_WINDOWS)
        self.shell_off.setEnabled(IS_WINDOWS)
        self.shell_on.clicked.connect(lambda *_: self._shell(True))
        self.shell_off.clicked.connect(lambda *_: self._shell(False))
        sh.addWidget(self.shell_on)
        sh.addWidget(self.shell_off)
        sh.addStretch(1)
        lay.addLayout(sh)
        lay.addStretch(1)
        return scroll

    def _build_about(self) -> QWidget:
        scroll, lay = self._scroller()
        lay.setAlignment(Qt.AlignHCenter)
        lay.addSpacing(10)
        logo = QHBoxLayout()
        logo.addStretch(1)
        logo.addWidget(LogoMark(120))
        logo.addStretch(1)
        lay.addLayout(logo)
        name = QLabel(branding.APP_NAME)
        name.setObjectName("Wordmark")
        spaced(name, 10)
        name.setAlignment(Qt.AlignCenter)
        t1 = QLabel(branding.TAGLINE)
        t1.setObjectName("H2")
        spaced(t1, 3)
        t1.setAlignment(Qt.AlignCenter)
        t2 = QLabel(branding.TAGLINE_2)
        t2.setObjectName("Tagline")
        spaced(t2, 2.2)
        t2.setAlignment(Qt.AlignCenter)
        for w in (name, t1, t2):
            lay.addWidget(w)
        self.about_dev = QLabel()
        self.about_dev.setAlignment(Qt.AlignCenter)
        self.about_dev.setObjectName("H2")
        self.about_line = QLabel()
        self.about_line.setObjectName("Muted")
        self.about_line.setAlignment(Qt.AlignCenter)
        self.about_line.setWordWrap(True)
        self.about_version = QLabel()
        self.about_version.setObjectName("Muted")
        self.about_version.setAlignment(Qt.AlignCenter)
        for w in (self.about_dev, self.about_line, self.about_version):
            lay.addWidget(w)
        self.contact_title = QLabel()
        self.contact_title.setObjectName("Section")
        self.contact_title.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.contact_title)
        links = QVBoxLayout()
        links.setSpacing(10)
        self.link_buttons: dict = {}
        for key, icon, handle, url in (("telegram", "telegram", branding.TELEGRAM_HANDLE, branding.TELEGRAM_URL),
                                       ("instagram", "instagram", branding.INSTAGRAM_HANDLE, branding.INSTAGRAM_URL)):
            b = QPushButton(f"  {key.capitalize()}   ·   @{handle}\n  {url}")
            b.setObjectName("Link")
            b.setCursor(Qt.PointingHandCursor)
            b.setIcon(qicon(icon, themes.palette()["cyan"], 26))
            b.setIconSize(QSize(26, 26))
            b.setMinimumHeight(64)
            b.setMaximumWidth(560)
            b.setToolTip(url)
            b.clicked.connect(lambda *_, u=url: open_url(u))
            links.addWidget(b, 0, Qt.AlignHCenter)
            self.link_buttons[key] = (b, icon, url)
        lay.addLayout(links)
        self.about_credit = QLabel(branding.CREDIT)
        self.about_credit.setObjectName("Tagline")
        spaced(self.about_credit, 3)
        self.about_credit.setAlignment(Qt.AlignCenter)
        lay.addSpacing(8)
        lay.addWidget(self.about_credit)
        lay.addStretch(1)
        return scroll

    def _shortcuts(self):
        for seq, fn in (("Ctrl+O", lambda: self.pick_files()), ("Ctrl+V", lambda: self.paste()),
                        ("Esc", lambda: self.cancel()), ("Ctrl+Return", lambda: self.start())):
            sc = QShortcut(QKeySequence(seq), self)
            sc.activated.connect(fn)

    # ------------------------------------------------------------------- theme + language
    def apply_theme(self):
        app = QApplication.instance()
        dark = True
        try:
            dark = app.palette().window().color().lightness() < 128
        except Exception:
            pass
        name = themes.resolve(self.theme_pref, dark)
        themes.set_current(name)
        self.current_theme = name
        app.setStyleSheet(themes.qss(name))
        self.root.refresh_theme()
        self.glow.refresh_theme()
        self.drop.refresh_icon()
        self.cat_drop.refresh_icon()
        for card in self.home_cards + self.cat_cards:
            card.refresh_icon()
        for key, (btn, icon, _url) in getattr(self, "link_buttons", {}).items():
            btn.setIcon(qicon(icon, themes.palette()["cyan"], 26))
        self._update_nav()
        self.root.update()

    def retranslate(self):
        L = self.lang
        t = lambda k, **kw: tr(L, k, **kw)
        x = lambda k, **kw: X(L, k, **kw)
        QApplication.instance().setLayoutDirection(Qt.RightToLeft if L == "ar" else Qt.LeftToRight)
        self.setWindowTitle(branding.APP_NAME)
        self._update_nav()
        self.drop.title.setText(t("drop_here"))
        self.drop.sub.setText(t("add_files"))
        self.cat_drop.title.setText(t("drop_here"))
        self.cat_drop.sub.setText(t("add_files"))
        self.tip.setText(x("paste"))
        self.quick_title.setText(x("quick"))
        self.recent_title.setText(x("recent"))
        for card in self.home_cards + self.cat_cards:
            card.apply_language(L)
        self._reflow_home()
        self.btn_add.setText(x("add_more"))
        self.btn_clear.setText(x("clear_all"))
        self.btn_cat_files.setText(t("add_files"))
        self.btn_cat_folder.setText(x("add_folder"))
        self.cat_folder_note.setText(x("folder_batch"))
        self.cat_tools_title.setText(x("tools"))
        self.sec_presets.setText(x("presets"))
        self.sec_convert.setText(x("convert_to"))
        self.sec_tools.setText(x("tools"))
        self.sec_settings.setText(x("settings"))
        self.no_common.setText(x("no_common"))
        for key, text in (("quality", t("quality")), ("limit", ""), ("max_side", t("max_side")), ("pages", t("pages")),
                          ("password", t("password")), ("ocr", t("ocr_langs")), ("angle", t("angle")),
                          ("scale", x("scale")), ("video_height", x("height")),
                          ("frame_time", x("frame_at"))):
            self.row_labels[key].setText(text)
        for key, field in self.fields.items():
            self.row_labels[key].setText(field.relabel(L))
        self.exists_label.setText(x("if_exists"))
        self._fill_combo(self.exists_box, [x("ex_rename"), x("ex_skip"), x("ex_replace")])
        self.btn_queue.setText(x("open_queue"))
        self.batch_page.retranslate(L)
        for studio in self.studios.values():
            studio.retranslate(L)
        for buttons in (self.home_studio_buttons, self.cat_studio_buttons):
            for name, button in buttons.items():
                button.setText(x(f"studio_{name}"))
        self.limit_check.setText(t("target_size"))
        self.strip_check.setText(t("strip_meta"))
        self._fill_combo(self.video_height, [x("orig")] + [f"{h}p" for h in self.video_height_values[1:]])
        self.out_btn.setText(t("choose"))
        self._update_out_label()
        self.btn_cancel.setText(t("cancel"))
        self.btn_folder.setText(t("open_folder"))
        self.btn_more.setText(x("convert_more"))
        self.hist_title.setText(sec.BY_ID["history"].title[1 if L == "ar" else 0])
        self.hist_sub.setText(sec.BY_ID["history"].desc[1 if L == "ar" else 0])
        self.hist.setHorizontalHeaderLabels([t("col_date"), t("col_job"), t("col_files"), t("col_status")])
        self.h_undo.setText(t("undo"))
        self.h_report.setText(t("report"))
        self.set_title.setText(sec.BY_ID["settings"].title[1 if L == "ar" else 0])
        self.lbl_lang.setText(x("lang"))
        self.lbl_theme.setText(x("theme"))
        self._fill_combo(self.theme_box, [x("theme_auto"), x("theme_dark"), x("theme_light")])
        self.motion_check.setText(x("reduce_motion"))
        self.motion_hint.setText(x("reduce_hint"))
        self.comp_title.setText(x("components"))
        self.comp.setHorizontalHeaderLabels([t("col_component"), t("col_status"), t("col_purpose")])
        self.dl_btn.setText("⬇  " + x("lang_dl"))
        self.shell_on.setText(t("register_shell"))
        self.shell_off.setText(t("unregister_shell"))
        self.about_dev.setText(f"{x('developer')}: {branding.DEVELOPER}")
        self.about_line.setText(x("about_line"))
        self.about_version.setText(f"{x('version')} {__version__}")
        self.contact_title.setText(x("contact"))
        for key, (btn, icon, url) in self.link_buttons.items():
            handle = branding.TELEGRAM_HANDLE if key == "telegram" else branding.INSTAGRAM_HANDLE
            btn.setText(f"  {key.capitalize()}   ·   @{handle}\n  {url}")
        self._update_count()
        self._update_continue()
        self.fill_presets()
        self._rebuild_choices()
        self._update_start_button()
        self.refresh_recent()
        if self.current_section in sec.TOOL_SECTIONS:
            self.open_category(self.current_section)

    @staticmethod
    def _fill_combo(combo, labels):
        current = combo.currentIndex()
        combo.blockSignals(True)
        combo.clear()
        for label in labels:
            combo.addItem(label)
        combo.setCurrentIndex(max(0, current))
        combo.blockSignals(False)

    # ----------------------------------------------------------------------------- navigation
    def _update_nav(self):
        L = self.lang
        pal = themes.palette()
        for sid, btn in self.nav.items():
            s = sec.BY_ID[sid]
            title = s.title[1 if L == "ar" else 0]
            btn.setText("" if self.compact else "  " + title)
            btn.setToolTip(title)
            on = sid == self.current_section
            btn.setChecked(on)
            btn.setProperty("compact", "true" if self.compact else "false")
            btn.setIcon(qicon(s.icon, pal["cyan"] if on else pal["muted"], 20))
            repolish(btn)

    def set_compact(self, on: bool):
        if on == self.compact:
            return
        self.compact = on
        self.sidebar.setFixedWidth(SIDEBAR_COMPACT if on else SIDEBAR_WIDE)
        self.brand.setVisible(not on)
        self.credit.setVisible(not on)
        self.version_label.setVisible(not on)
        self._update_nav()

    def navigate(self, sid: str, animate: bool = True):
        self.current_section = sid
        self._update_nav()
        self._update_continue()
        if sid == "home":
            self.refresh_recent()
            self.go(PAGE_HOME, animate)
        elif sid in sec.TOOL_SECTIONS:
            self.open_category(sid)
            self.go(PAGE_CATEGORY, animate)
        elif sid == "history":
            self.refresh_history()
            self.go(PAGE_HISTORY, animate)
        elif sid == "settings":
            self.refresh_components()
            self.go(PAGE_SETTINGS, animate)
        elif sid == "about":
            self.go(PAGE_ABOUT, animate)

    def go(self, page: int, animate: bool = True):
        self.stack.setCurrentIndex(page)
        if not animate or not MOTION["on"]:
            return
        try:
            w = self.stack.currentWidget()
            effect = QGraphicsOpacityEffect(w)
            w.setGraphicsEffect(effect)
            anim = QPropertyAnimation(effect, b"opacity", self)
            anim.setDuration(200)
            anim.setStartValue(0.0)
            anim.setEndValue(1.0)
            anim.setEasingCurve(QEasingCurve.OutCubic)
            anim.finished.connect(lambda: w.setGraphicsEffect(None))
            self._anim = anim
            anim.start()
        except Exception:
            pass

    def reset(self):
        self.files.clear()
        self.selected = None
        self._forget_typed()
        self.pending_quick = None
        self._rebuild_files()
        self.navigate(self.current_section if self.current_section in ("home",) + sec.TOOL_SECTIONS else "home")

    def _update_continue(self):
        n = len(self.files)
        for btn in (self.home_continue, self.cat_continue):
            btn.setVisible(n > 0 and self.worker is None)
            btn.setText(X(self.lang, "continue", n=n))

    # ------------------------------------------------------------------------ home + categories
    def _columns(self) -> int:
        w = self.width() - (SIDEBAR_COMPACT if self.compact else SIDEBAR_WIDE) - 60
        return 4 if w >= 1020 else 3 if w >= 760 else 2 if w >= 520 else 1

    def _reflow(self, grid, cards):
        clear_keep = [c for c in cards]
        while grid.count():
            item = grid.takeAt(0)
            w = item.widget()
            if w is not None:
                w.setParent(None)
        cols = self._columns()
        for i, card in enumerate(clear_keep):
            grid.addWidget(card, i // cols, i % cols)

    def _reflow_home(self):
        self._reflow(self.home_grid, self.home_cards)

    def open_category(self, sid: str):
        s = sec.BY_ID[sid]
        i = 1 if self.lang == "ar" else 0
        self.cat_icon.setPixmap(icon_pixmap(s.icon, themes.palette()["cyan"], 34))
        self.cat_title.setText(s.title[i])
        self.cat_desc.setText(s.desc[i])
        self.cat_extra.setVisible(s.extra == "folder")
        for name, button in self.cat_studio_buttons.items():
            button.setVisible(name in STUDIOS_OF.get(s.id, ()))
        self.cat_studios.setVisible(s.id in STUDIOS_OF)
        for c in self.cat_cards:
            c.setParent(None)
            c.deleteLater()
        self.cat_cards = []
        for tool in s.tools:
            card = ToolCard(tool, self.lang)
            card.clicked.connect(lambda t=tool: self.use_tool(t))
            self.cat_cards.append(card)
        self._reflow(self.cat_grid, self.cat_cards)
        self._update_continue()

    def use_tool(self, tool: sec.Tool):
        if self.worker:
            self.toasts.show("info", X(self.lang, "job_running"))
            return
        state, why = sec.tool_state(tool)
        if state != "ready":
            self.toasts.show("info", X(self.lang, "unavailable", why=why))
            return
        self.pending_quick = (tool.action, tool.target, tool.preset)
        if self.files:
            self._rebuild_choices()
            self._apply_pending_quick()
            self.go(PAGE_WORK)
            return
        self.pick_files(sec.file_filter(tool, self.lang))

    def refresh_recent(self):
        clear_layout(self.recent_box)
        try:
            jobs = history.recent(5)
        except Exception:
            jobs = []
        if not jobs:
            empty = QLabel(X(self.lang, "no_recent"))
            empty.setObjectName("Muted")
            self.recent_box.addWidget(empty)
            return
        for job in jobs:
            row = RecentRow(job, self.lang)
            row.clicked.connect(lambda j=job: self._open_recent(j))
            self.recent_box.addWidget(row)

    def _open_recent(self, job: dict):
        for o in job.get("outputs", []):
            p = Path(o["path"])
            if p.exists():
                reveal(p)
                return
        self.toasts.show("info", X(self.lang, "no_recent"))

    # --------------------------------------------------------------------------------- files
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
            self.drop_overlay.present(self.root.rect(), X(self.lang, "drop_to_add"))

    def dragLeaveEvent(self, e):
        self.drop_overlay.dismiss()

    def dropEvent(self, e):
        self.drop_overlay.dismiss()
        self.add_paths([u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()])

    def pick_files(self, filter_text: Optional[str] = None):
        names, _ = QFileDialog.getOpenFileNames(self, tr(self.lang, "add_files"), "", filter_text or "")
        if names:
            self.add_paths(names)
        else:
            self.pending_quick = None

    def pick_folder(self):
        d = QFileDialog.getExistingDirectory(self, X(self.lang, "add_folder"))
        if d:
            self.add_paths([d])

    def paste(self):
        cb = QGuiApplication.clipboard()
        mime = cb.mimeData()
        if mime is None:
            return
        if mime.hasUrls():
            self.add_paths([u.toLocalFile() for u in mime.urls() if u.isLocalFile()])
        elif mime.hasImage():
            img = cb.image()
            folder = data_dir() / "clipboard"
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / f"clipboard_{time.strftime('%Y%m%d_%H%M%S')}.png"
            if not img.isNull() and img.save(str(path)):
                self.add_paths([str(path)])

    def add_paths(self, paths):
        if self.stack.currentIndex() == PAGE_BATCH:
            self.batch_page.add(expand_paths(paths))
            return
        if self.current_studio() is not None:
            self.current_studio().add(expand_paths(paths))
            return
        known = set(self.files)
        rejected = []
        added = 0
        for p in expand_paths(paths):
            if p in known:
                continue
            if kind_of(p) == "unknown":
                ext = p.suffix.lower().lstrip(".")
                rejected.append(X(self.lang, "unsupported", name=p.name,
                                  hint=formats.UNSUPPORTED.get(ext, f".{ext} files can't be converted yet")))
                continue
            if p.suffix.lower() in (".heic", ".heif") and not engines.have_module("pillow_heif"):
                rejected.append(X(self.lang, "need_heif", name=p.name))
                continue
            self.files.append(p)
            known.add(p)
            added += 1
        if rejected:
            self.toasts.show("error", rejected[0] + (f"  (+{len(rejected) - 1})" if len(rejected) > 1 else ""), 7000)
        self._rebuild_files()
        if self.files:
            self.go(PAGE_WORK, animate=self.stack.currentIndex() != PAGE_WORK)
            self._apply_pending_quick()
        else:
            self.pending_quick = None

    def queue_paths(self, paths):
        self.pending.extend(paths)
        self.add_timer.start(350)

    def _flush_pending(self):
        paths, self.pending = self.pending, []
        self.add_paths(paths)
        self.raise_()
        self.activateWindow()

    def show_info(self, path):
        try:
            rows = info.describe(path)
            if any(k == "Encrypted" and v.startswith("yes - enter") for k, v in rows):
                password, ok = QInputDialog.getText(self, X(self.lang, "file_info"), X(self.lang, "file_pw"),
                                                    QLineEdit.Password)
                if ok and password:
                    rows = info.describe(path, password)
        except Exception as exc:
            self.toasts.show("error", str(exc), 7000)
            return
        names = info.LABELS_AR if self.lang == "ar" else {}
        body = "<br>".join(f"<b>{html.escape(names.get(k, k))}</b>: {html.escape(str(v))}" for k, v in rows)
        QMessageBox.information(self, X(self.lang, "file_info"), body)

    def reveal_output(self, path):
        reveal(path)

    def remove_file(self, path):
        if path in self.files:
            self.files.remove(path)
        self._forget_typed()
        self._rebuild_files()
        if not self.files:
            self.navigate(self.current_section if self.current_section in ("home",) + sec.TOOL_SECTIONS else "home")

    def clear_files(self):
        self.files.clear()
        self.selected = None
        self._forget_typed()
        self._rebuild_files()
        self.navigate(self.current_section if self.current_section in ("home",) + sec.TOOL_SECTIONS else "home")

    def _forget_typed(self):
        """Passwords and page numbers belong to the files they were typed for."""
        for widget in [self.password, self.pages] + [self.fields[k].input for k in flds.SECRETS]:
            widget.setText("")
        self.exists_box.setCurrentIndex(0)

    def _rebuild_files(self):
        clear_layout(self.files_layout)
        for p in self.files:
            self.files_layout.addWidget(FileCard(p, self.remove_file, self.show_info))
        self.files_layout.addStretch(1)
        self._update_count()
        self._update_continue()
        self.fill_presets()
        self._rebuild_choices()

    def _update_count(self):
        self.count_label.setText(X(self.lang, "files_ready", n=len(self.files)))

    def _apply_pending_quick(self):
        if not self.pending_quick:
            return
        action, target, preset = self.pending_quick
        self.pending_quick = None
        if preset:
            for i in range(self.preset_box.count()):
                if self.preset_box.itemData(i) == preset:
                    self.preset_box.setCurrentIndex(i)
                    return
        elif (action, target) in self.chip_buttons:
            self.select_choice((action, target))
            return
        self.toasts.show("info", X(self.lang, "tool_not_for_files"))

    # ---------------------------------------------------------------- choices and presets
    def fill_presets(self):
        self.preset_box.blockSignals(True)
        self.preset_box.clear()
        self.preset_box.addItem(X(self.lang, "none"), None)
        if self.files:
            for p in presets.for_paths(self.files):
                self.preset_box.addItem("⭐ " + (p.name_ar if self.lang == "ar" else p.name), p.id)
        self.preset_box.blockSignals(False)
        self.preset_note.setText("")

    def _rebuild_choices(self):
        clear_layout(self.grid_convert)
        clear_layout(self.grid_tools)
        self.chip_buttons = {}
        self.offers = core.offers(self.files) if self.files else []
        include_archive = bool(self.pending_quick and self.pending_quick[0] == "archive")
        self.choices = ch.build_choices(self.offers, self.files, self.lang, include_archive) if self.files else []
        counters = {"convert": 0, "tools": 0}
        cols = {"convert": 3, "tools": 2}
        for c in self.choices:
            btn = QPushButton(c.text)
            btn.setCheckable(True)
            btn.setProperty("chip", "true")
            btn.setProperty("cat", c.cat)
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda _=False, key=c.key: self.select_choice(key))
            grid = self.grid_convert if c.section == "convert" else self.grid_tools
            n = counters[c.section]
            grid.addWidget(btn, n // cols[c.section], n % cols[c.section])
            counters[c.section] += 1
            self.chip_buttons[c.key] = btn
        self.sec_convert.setVisible(counters["convert"] > 0)
        self.sec_tools.setVisible(counters["tools"] > 0)
        self.no_common.setVisible(bool(self.files) and not self.choices)
        if self.selected not in self.chip_buttons:
            self.selected = None
        self._sync_selection()

    def select_choice(self, key):
        if self.selected and self.selected[0] != key[0]:
            self.pages.setText("")                  # pages typed for one tool must not follow into another
        self.selected = key
        if self.preset_box.currentData():
            self.preset_box.blockSignals(True)
            self.preset_box.setCurrentIndex(0)
            self.preset_box.blockSignals(False)
            self.preset_note.setText("")
        self._sync_selection()

    def _sync_selection(self):
        for key, btn in self.chip_buttons.items():
            btn.setChecked(key == self.selected)
        kind = kind_of(self.files[0]) if self.files else "unknown"
        action, target = self.selected if self.selected else (None, None)
        visible = ch.relevant_controls(action, target, kind)
        for key, widget in self.rows.items():
            show = key in visible
            widget.setVisible(show)
            self.row_labels[key].setVisible(show and key not in ("strip", "keep_aspect", "trim_copy"))
        self.pages.setPlaceholderText("1-3; 4-6; 7-" if action == "pdf_split" else "1-3, 5")
        self.sec_settings.setVisible(bool(visible))
        self.settings_box.setVisible(bool(visible))
        self._update_start_button()
        self._schedule_estimate()

    def _preset_changed(self):
        pid = self.preset_box.currentData()
        if not pid:
            self.preset_note.setText("")
            self._update_start_button()
            return
        self.selected = None
        for btn in self.chip_buttons.values():
            btn.setChecked(False)
        p = presets.find(pid)
        o = p.options
        if "quality" in o:
            self.quality.setValue(o["quality"])
        self.limit_check.setChecked("target_size" in o)
        if "target_size" in o:
            mb = o["target_size"] / 1024 ** 2
            self.limit_unit.setCurrentIndex(1 if mb >= 1 else 0)
            self.limit_value.setValue(mb if mb >= 1 else o["target_size"] / 1024)
        self.strip_check.setChecked(bool(o.get("strip_metadata", False)))
        self.max_side.setValue(o.get("max_side", 0) or 0)
        if "ocr_langs" in o:
            self.ocr_langs.setCurrentText(o["ocr_langs"])
        if "video_height" in o and o["video_height"] in self.video_height_values:
            self.video_height.setCurrentIndex(self.video_height_values.index(o["video_height"]))
        self.preset_note.setText(friendly_label(" + ".join(s.label() for s in p.steps), self.lang))
        for w in self.rows.values():
            w.setVisible(False)
        for lab in self.row_labels.values():
            lab.setVisible(False)
        self.sec_settings.setVisible(False)
        self.settings_box.setVisible(False)
        self._update_start_button()

    def _update_start_button(self):
        pid = self.preset_box.currentData()
        ready = bool(self.files) and (pid is not None or self.selected is not None) and self.worker is None
        action, target = self.selected if self.selected else (None, None)
        if pid:
            p = presets.find(pid)
            text = f"⭐ {p.name_ar if self.lang == 'ar' else p.name} · {len(self.files)}"
        else:
            text = ch.summary(action, target, len(self.files), self.lang)
        self.btn_start.setText(text)
        self.btn_start.setEnabled(ready)

    # ------------------------------------------------------------------- size preview
    def _schedule_estimate(self, *_):
        self.estimate_label.setVisible(False)
        self.preview_label.setVisible(False)
        self.est_token += 1                          # a preview still being made is now stale
        self.est_timer.start(450)

    def _run_estimate(self):
        if len(self.files) != 1 or not self.selected:
            return
        if kind_of(self.files[0]) == "video" and engines.available("ffmpeg"):
            self.est_token += 1
            QThreadPool.globalInstance().start(_Estimate(self.est_token, self.files[0], None, self.collect_options(),
                                                         self.est_signals))
            return
        if kind_of(self.files[0]) != "image":
            return
        action, target = self.selected
        if action not in ("convert", "compress") or self.preset_box.currentData() \
                or ("limit" in self._shown() and self.limit_check.isChecked()):
            return
        fmt = target or (self.files[0].suffix.lower().lstrip(".") or "jpg")
        fmt = "jpg" if fmt == "jpeg" else fmt
        if fmt not in images.PIL_FORMAT:
            return
        self.est_token += 1
        QThreadPool.globalInstance().start(_Estimate(self.est_token, self.files[0], fmt, self.collect_options(),
                                                     self.est_signals))

    def _estimate_ready(self, token, data):
        if token != self.est_token or not data or not self.files:
            return
        try:
            before = self.files[0].stat().st_size
        except OSError:
            return
        size = data["bytes"]
        if size is not None:
            change = f"{round((size - before) / before * 100):+d}%" if before else ""
            self.estimate_label.setText(
                tr(self.lang, "preview_size", s=f"{human_size(size)}  ({human_size(before)}, {change})"))
            self.estimate_label.setVisible(True)
        picture = QPixmap()
        picture.loadFromData(data["png"])
        self.preview_label.setPixmap(picture)
        self.preview_label.setVisible(True)

    # ------------------------------------------------------------------------------ run
    def _shown(self) -> set:
        """Keys of the settings the chosen tool shows. A preset shows none: it brings its own values."""
        if self.preset_box.currentData() or not self.selected or not self.files:
            return set()
        return ch.relevant_controls(*self.selected, kind_of(self.files[0]))

    def collect_options(self) -> Options:
        base = Options(out_dir=self.out_dir, on_exists=("rename", "skip", "replace")[max(0, self.exists_box.currentIndex())])
        pid = self.preset_box.currentData()
        if pid:
            return presets.find(pid).apply(base)
        shown, new = self._shown(), {}
        if "quality" in shown:
            new["quality"] = self.quality.value()
        if "strip" in shown:
            new["strip_metadata"] = self.strip_check.isChecked()
        if "max_side" in shown:
            new["max_side"] = self.max_side.value() or None
        if "pages" in shown:
            new["page_spec"] = self.pages.text().strip()
        if "password" in shown:
            new["password"] = self.password.text() or None
        if "ocr" in shown:
            new["ocr_langs"] = self.ocr_langs.currentText().strip() or "ara+eng"
        if "angle" in shown:
            new["angle"] = int(self.angle.currentText() or 90)
        if "scale" in shown:
            new["scale"] = int(self.scale.currentText() or 2)
        if "limit" in shown and self.limit_check.isChecked():
            mult = 1024 if self.limit_unit.currentText() == "KB" else 1024 ** 2
            new["target_size"] = int(self.limit_value.value() * mult)
        idx = self.video_height.currentIndex()
        if "video_height" in shown and 0 < idx < len(self.video_height_values):
            new["video_height"] = self.video_height_values[idx]
        if "frame_time" in shown and self.frame_time.value() > 0:
            new["frame_time"] = float(self.frame_time.value())
        for key, field in self.fields.items():
            if key in shown and key != "new_password2":
                value = field.value()
                if value is not None:
                    new[key] = value
        return base.but(**new)

    def start(self, allow_download: bool = False):
        if self.worker or not self.files:
            return
        if self.batch_page.busy:
            self.toasts.show("info", X(self.lang, "job_running"))
            return
        if "new_password" in self._shown() and self.fields["new_password"].value() != self.fields["new_password2"].value():
            self.toasts.show("error", X(self.lang, "pw_mismatch"))
            return
        pid = self.preset_box.currentData()
        opts = self.collect_options()
        if allow_download:
            opts = opts.but(allow_download=True)
        if pid:
            steps = presets.find(pid).steps
        elif self.selected:
            steps = [core.Step(*self.selected)]
        else:
            return
        if opts.on_exists == "replace" and QMessageBox.question(
                self, branding.APP_NAME, X(self.lang, "replace_q")) != QMessageBox.Yes:
            return
        multi = core.ACTIONS[steps[0].action].multi
        self.clear_results()
        names = [", ".join(p.name for p in self.files[:3])] if multi else [p.name for p in self.files]
        for name in names:
            card = ResultCard(name, self.lang)
            self.results_layout.insertWidget(self.results_layout.count() - 1, card)
            self.cards.append(card)
        self.res_title.setText(X(self.lang, "working"))
        self.res_sub.setText("")
        self.btn_cancel.setVisible(True)
        self.btn_folder.setVisible(False)
        self.btn_more.setVisible(False)
        self.effects.set_busy(True)               # decorative animation pauses while a conversion runs
        self.go(PAGE_RESULTS)
        self.worker = BatchWorker(self.files, steps, opts, self)
        self.worker.progress.connect(self._on_progress)
        self.worker.one_done.connect(self._on_one_done)
        self.worker.all_done.connect(self._on_all_done)
        self._update_start_button()
        self._update_continue()
        self.worker.start()

    def clear_results(self):
        self.cards.clear()
        clear_layout(self.results_layout)
        self.results_layout.addStretch(1)

    def cancel(self):
        if self.worker:
            self.worker.cancel.set()
            self.btn_cancel.setEnabled(False)

    def _on_progress(self, i, n, frac, msg):
        if 0 <= i < len(self.cards):
            self.cards[i].set_progress(frac, msg)

    def _on_one_done(self, i, r):
        if 0 <= i < len(self.cards):
            card = self.cards[i]
            card.set_result(r)
            if r.ok and r.outputs:
                card.b_open.clicked.connect(lambda *_, p=r.outputs[0]: open_path(p))
                card.b_show.clicked.connect(lambda *_, p=r.outputs[0]: reveal(p))
                card.b_report.clicked.connect(lambda *_, j=r.job_id: self._show_report(j))
                card.b_undo.clicked.connect(lambda *_, j=r.job_id, c=card: self._undo(j, c))

    def _on_all_done(self, results):
        self.worker.wait()
        self.worker = None
        self.effects.set_busy(False)
        ok = [r for r in results if r.ok]
        bad = [r for r in results if not r.ok and not r.cancelled]
        self.btn_cancel.setVisible(False)
        self.btn_cancel.setEnabled(True)
        self.btn_folder.setVisible(bool(ok))
        self.btn_more.setVisible(True)
        self.res_title.setText(("✓ " + X(self.lang, "all_done")) if not bad else "⚠ " + X(self.lang, "some_failed", n=len(bad)))
        before = after = 0
        for r in ok:
            if not r.outputs:
                continue
            try:
                before += sum(f.stat().st_size for f in r.sources if f.is_file())
                after += sum(_bytes_of(o) for o in r.outputs)
            except OSError:
                pass
        self.res_sub.setText(X(self.lang, "total_size", a=human_size(before), b=human_size(after),
                               p=f"{round((after - before) / before * 100):+d}") if before else "")
        if ok and not bad:
            self.toasts.show("success", X(self.lang, "done_toast", n=len(ok)))
        elif bad:
            self.toasts.show("error", f"{X(self.lang, 'some_failed', n=len(bad))}: {bad[0].error}", 7000)
        self._update_start_button()
        self._update_continue()
        missing = sorted({l for r in results for l in r.report.get("missing_languages", [])})
        if missing:
            answer = QMessageBox.question(self, branding.APP_NAME, tr(self.lang, "download_lang") + "\n" + ", ".join(missing))
            if answer == QMessageBox.Yes:
                self.start(allow_download=True)

    def _open_first_folder(self):
        for card in self.cards:
            if card.result and card.result.ok and card.result.outputs:
                reveal(card.result.outputs[0])
                return

    def _undo(self, job_id, card):
        res = history.undo(job_id)
        card.detail.setText(("↩ " + ", ".join(Path(a).name for a, _ in res["removed"])) if res["removed"] else
                            "; ".join(why for _, why in res["skipped"]))
        card.status.setText("↩")
        for b in (card.b_open, card.b_show, card.b_undo, card.b_report):
            b.setVisible(False)
        self.toasts.show("info", X(self.lang, "undo_done"))

    def _show_report(self, job_id):
        job = history.get(job_id) if job_id else None
        if job:
            QMessageBox.information(self, tr(self.lang, "report"), history.format_report(job["report"]))

    # ------------------------------------------------------------------- output folder
    def pick_out_dir(self):
        d = QFileDialog.getExistingDirectory(self, tr(self.lang, "output_folder"))
        if d:
            self.out_dir = Path(d)
            self._update_out_label()

    def reset_out_dir(self):
        self.out_dir = None
        self._update_out_label()

    def _update_out_label(self):
        self.out_label.setText(f"📁  {tr(self.lang, 'output_folder')}: " +
                               (str(self.out_dir) if self.out_dir else X(self.lang, "keep_folder")))

    # ----------------------------------------------------------------------- history + settings
    def selected_row(self, table) -> Optional[int]:
        rows = table.selectionModel().selectedRows()
        return rows[0].row() if rows else None

    def refresh_history(self):
        rows = history.recent(200)
        self.hist.setRowCount(len(rows))
        self.hist_ids = []
        for r, j in enumerate(rows):
            state = "↩" if j["undone"] else ("✓" if j["ok"] else "✕")
            vals = [time.strftime("%Y-%m-%d %H:%M", time.localtime(j["ts"])), friendly_label(j["label"], self.lang),
                    ", ".join(Path(s).name for s in j["sources"])[:80], state]
            for c, v in enumerate(vals):
                self.hist.setItem(r, c, QTableWidgetItem(v))
            self.hist_ids.append(j["id"])

    def _hist_id(self) -> Optional[int]:
        row = self.selected_row(self.hist)
        return self.hist_ids[row] if row is not None and row < len(self.hist_ids) else None

    def _undo_selected_history(self):
        jid = self._hist_id()
        if jid:
            res = history.undo(jid)
            QMessageBox.information(self, tr(self.lang, "undo"),
                                    "\n".join([f"✓ {Path(a).name}" for a, _ in res["removed"]] +
                                              [f"– {Path(a).name}: {why}" for a, why in res["skipped"]]) or "—")
            self.refresh_history()

    def _report_selected_history(self):
        self._show_report(self._hist_id())

    def refresh_components(self):
        engines.forget()
        rows = engines.status(with_versions=False)
        self.comp.setRowCount(len(rows))
        for r, row in enumerate(rows):
            vals = [row["title"], ("✓ " + X(self.lang, "ready")) if row["ok"] else ("– " + X(self.lang, "missing_c")), row["purpose"]]
            for c, v in enumerate(vals):
                self.comp.setItem(r, c, QTableWidgetItem(v))
        for card in self.home_cards + self.cat_cards:
            card.refresh_state()

    def _set_language(self, code):
        if code and code != self.lang:
            self.lang = code
            self.settings.setValue("lang", code)
            self.retranslate()

    def _set_theme(self, key):
        if key:
            self.theme_pref = key
            self.settings.setValue("theme", key)
            self.apply_theme()

    def _set_reduce_motion(self, on: bool):
        self.reduce_motion = on
        self.settings.setValue("reduce_motion", "true" if on else "false")
        self.effects.set_reduced(on)

    def _download_language(self, code, status_label):
        if self.dl_worker or not code:
            return
        status_label.setText("…")
        self.dl_worker = DownloadWorker([code], parent=self)

        def finished(ok, message):
            self.dl_worker.wait()
            self.dl_worker = None
            status_label.setText("✓" if ok else message[:80])
        self.dl_worker.done.connect(finished)
        self.dl_worker.start()

    def _shell(self, on: bool):
        from .. import shell_integration as si
        try:
            si.register() if on else si.unregister()
            self.toasts.show("success", "OK")
        except OSError as exc:
            self.toasts.show("error", str(exc))

    # ------------------------------------------------------------------------------ events
    def _on_resize(self):
        if not hasattr(self, "effects"):
            return
        self.set_compact(self.width() < 1000)
        self.body.setDirection(QBoxLayout.Direction.TopToBottom if self.width() < 980 else QBoxLayout.Direction.LeftToRight)
        self._reflow_home()
        if self.cat_cards:
            self._reflow(self.cat_grid, self.cat_cards)
        if self.drop_overlay.isVisible():
            self.drop_overlay.setGeometry(self.root.rect())
        self.toasts.reposition()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._on_resize()

    def changeEvent(self, e):
        super().changeEvent(e)
        if hasattr(self, "effects"):
            self.effects.refresh()

    def showEvent(self, e):
        super().showEvent(e)
        if hasattr(self, "effects"):
            self.effects.refresh()

    def closeEvent(self, e):
        for name, studio in self.studios.items():
            if not studio.confirm_discard():
                self.open_studio(name)
                e.ignore()
                return
        for studio in self.studios.values():
            studio.stop()
        if self.worker:
            self.worker.cancel.set()
            self.worker.wait(5000)
        self.batch_page.stop()
        e.accept()


# ----------------------------------------------------------------------------- entry point
def _forward_to_running_instance(paths: list[str]) -> bool:
    sock = QLocalSocket()
    sock.connectToServer(SERVER_NAME)
    if not sock.waitForConnected(300):
        return False
    sock.write(json.dumps(paths).encode("utf-8"))
    sock.flush()
    sock.waitForBytesWritten(1000)
    sock.disconnectFromServer()
    return True


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if IS_WINDOWS:
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("ZAIDEX.App")
        except Exception:
            pass
    app = QApplication.instance() or QApplication([branding.APP_NAME.lower()])
    app.setApplicationName(branding.APP_NAME)
    app.setApplicationDisplayName(branding.APP_NAME)
    app.setWindowIcon(QIcon(logo_pixmap(128)))
    paths = [str(Path(a).resolve()) for a in args if not a.startswith("--")]
    if _forward_to_running_instance(paths):
        return 0
    server = QLocalServer()
    QLocalServer.removeServer(SERVER_NAME)
    server.listen(SERVER_NAME)
    win = MainWindow()

    def on_connection():
        conn = server.nextPendingConnection()
        if conn is None:
            return

        def read():
            try:
                win.queue_paths(json.loads(bytes(conn.readAll()).decode("utf-8")))
            except ValueError:
                pass
        conn.readyRead.connect(read)
        conn.waitForReadyRead(200)
        read()

    server.newConnection.connect(on_connection)
    win.show()
    if paths:
        win.add_paths(paths)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
