"""What the three studios (OCR, speech, PDF) share: background tasks with progress and cancel, translated widgets,
and a guard for unsaved work."""
from __future__ import annotations

import shutil
import tempfile
import threading
from pathlib import Path

from PySide6.QtCore import QThread, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (QFileDialog, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QMessageBox, QProgressBar,
                               QPushButton, QVBoxLayout, QWidget)

from .. import branding, core
from ..formats import kind_of
from ..model import Cancelled, ConversionError, Options

COMMON = {
    "en": {"cancel": "Cancel", "busy": "Please wait for the current task to finish", "done": "Done",
           "cancelled": "Cancelled", "working": "Working…", "saved": "Saved: {name}", "password": "Password of this file:",
           "discard": "Your changes have not been saved. Discard them?",
           "not_source": "Choose another name - the original file is never overwritten",
           "wrong": "This file type cannot be opened here: {name}"},
    "ar": {"cancel": "إلغاء", "busy": "انتظر حتى تنتهي المهمة الحالية", "done": "تم",
           "cancelled": "أُلغي", "working": "جارٍ العمل…", "saved": "حُفظ: {name}", "password": "كلمة سر هذا الملف:",
           "discard": "لم تُحفظ تعديلاتك. تجاهلها؟",
           "not_source": "اختر اسمًا آخر - الملف الأصلي لا يُكتب فوقه أبدًا",
           "wrong": "لا يمكن فتح هذا النوع هنا: {name}"},
}


class Task(QThread):
    progress = Signal(float, str)
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, fn, parent=None):
        super().__init__(parent)
        self.fn = fn
        self.cancel = threading.Event()

    def run(self):
        try:
            value = self.fn(lambda f, m="": self.progress.emit(f, m), self.cancel)
        except Cancelled:
            self.failed.emit("")
        except Exception as exc:                        # a studio must never take the window down
            self.failed.emit(str(exc) or type(exc).__name__)
        else:
            self.done.emit(value)


def run_engine(files, action: str, target, opts: Options, progress, cancel):
    """One engine job inside a Task; returns its Result or raises with a readable message."""
    r = core.run_batch(files, [core.Step(action, target)], opts, cancel=cancel,
                       progress=lambda i, n, f, m: progress(f, m), log=opts.out_dir is None)[0]
    if r.cancelled:
        raise Cancelled()
    if not r.ok:
        raise ConversionError(r.error)
    return r


def pixmap(picture) -> QPixmap:
    """PIL picture -> QPixmap."""
    rgb = picture.convert("RGB")
    image = QImage(rgb.tobytes(), rgb.width, rgb.height, rgb.width * 3, QImage.Format_RGB888)
    return QPixmap.fromImage(image.copy())          # copy: the image must not point into a bytes object that goes away


class StudioPage(QWidget):
    TEXT: dict = {"en": {}, "ar": {}}

    def __init__(self, host):
        super().__init__()
        self.host, self.lang = host, "en"
        self.task = None
        self.dirty = False
        self._temp = None
        self._labelled: list = []
        self._controls: list = []
        self.layout_ = QVBoxLayout(self)
        self.title = self.label("title", "H1")
        self.hint = self.label("hint", "Muted")
        self.hint.setWordWrap(True)
        self.layout_.addWidget(self.title)
        self.layout_.addWidget(self.hint)

    @property
    def temp(self) -> Path:
        if self._temp is None:
            self._temp = Path(tempfile.mkdtemp(prefix="zaidex-page-"))
        return self._temp

    def add_status_row(self):
        row = QHBoxLayout()
        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setTextVisible(False)
        self.bar.setVisible(False)
        self.status = QLabel("")
        self.status.setObjectName("Muted")
        self.status.setWordWrap(True)
        self.b_cancel = QPushButton()
        self.b_cancel.clicked.connect(lambda *_: self.cancel())
        self.b_cancel.setVisible(False)
        self._labelled.append((self.b_cancel, "cancel"))
        row.addWidget(self.status, 1)
        row.addWidget(self.bar, 1)
        row.addWidget(self.b_cancel)
        self.layout_.addLayout(row)

    # ------------------------------------------------------------------------------ text
    def t(self, key: str, **kw) -> str:
        table = self.TEXT.get(self.lang, self.TEXT["en"])
        text = table.get(key) or COMMON.get(self.lang, COMMON["en"]).get(key) or self.TEXT["en"].get(key, key)
        return text.format(**kw) if kw else text

    def label(self, key: str, name: str = "Section") -> QLabel:
        widget = QLabel()
        widget.setObjectName(name)
        self._labelled.append((widget, key))
        return widget

    def button(self, layout, key: str, fn, primary: bool = False, guard: bool = True) -> QPushButton:
        b = QPushButton()
        if primary:
            b.setObjectName("Primary")
        b.clicked.connect(lambda *_: fn())
        layout.addWidget(b)
        self._labelled.append((b, key))
        if guard:
            self._controls.append(b)
        return b

    def retranslate(self, lang: str) -> None:
        self.lang = lang
        for widget, key in self._labelled:
            widget.setText(self.t(key))
        self.refresh()

    def refresh(self) -> None:
        """Enable/disable controls according to the page's state."""
        for w in self._controls:
            w.setEnabled(not self.busy)

    # ------------------------------------------------------------------------------ tasks
    @property
    def busy(self) -> bool:
        return self.task is not None

    def run(self, fn, on_done) -> None:
        if self.busy:
            self.toast("info", self.t("busy"))
            return
        self.task = Task(fn, self)
        self.task.progress.connect(self._progress)
        self.task.done.connect(lambda value: self._finish(lambda: on_done(value)))
        self.task.failed.connect(lambda message: self._finish(lambda: self._failed(message)))
        self.bar.setValue(0)
        self.bar.setVisible(True)
        self.b_cancel.setVisible(True)
        self.status.setText(self.t("working"))
        self.host.effects.set_busy(True)
        self.refresh()
        self.task.start()

    def _progress(self, fraction: float, message: str) -> None:
        self.bar.setValue(int(max(0.0, min(1.0, fraction)) * 100))
        if message:
            self.status.setText(message)

    def _finish(self, then) -> None:
        self.task.wait()
        self.task = None
        self.host.effects.set_busy(False)
        self.bar.setVisible(False)
        self.b_cancel.setVisible(False)
        self.status.setText("")
        try:
            then()
        except Exception as exc:
            self.toast("error", str(exc))
        self.refresh()

    def _failed(self, message: str) -> None:
        if message:
            self.status.setText(message)
            self.toast("error", message)
        else:
            self.status.setText(self.t("cancelled"))

    def cancel(self) -> None:
        if self.task:
            self.task.cancel.set()

    def stop(self) -> None:
        """The window is closing."""
        if self.task:
            self.task.cancel.set()
            self.task.wait(5000)
        if self._temp is not None:
            shutil.rmtree(self._temp, ignore_errors=True)
            self._temp = None

    # ------------------------------------------------------------------------------ helpers
    def toast(self, kind: str, text: str) -> None:
        self.host.toasts.show(kind, text, 7000)

    def confirm(self, text: str) -> bool:
        return QMessageBox.question(self, branding.APP_NAME, text) == QMessageBox.Yes

    def confirm_discard(self) -> bool:
        return not self.dirty or self.confirm(self.t("discard"))

    def ask_password(self):
        value, ok = QInputDialog.getText(self, branding.APP_NAME, self.t("password"), QLineEdit.Password)
        return value if ok and value else None

    def pdf_password(self, path: Path):
        """None when the PDF opens without one; otherwise what the user types."""
        import pikepdf
        if kind_of(path) != "pdf":
            return None
        try:
            with pikepdf.open(path):
                return None
        except pikepdf.PasswordError:
            return self.ask_password()
        except pikepdf.PdfError:
            return None                                  # the job itself explains a damaged file

    def pick(self, key: str, pattern: str, many: bool = False):
        if many:
            names, _ = QFileDialog.getOpenFileNames(self, self.t(key), "", pattern)
            return [Path(n) for n in names]
        name, _ = QFileDialog.getOpenFileName(self, self.t(key), "", pattern)
        return Path(name) if name else None

    def save_as(self, suggestion: str, pattern: str, source=None):
        name, _ = QFileDialog.getSaveFileName(self, self.t("done"), suggestion, pattern)
        if not name:
            return None
        dest = Path(name)
        if source and dest.exists() and dest.samefile(source):
            self.toast("error", self.t("not_source"))
            return None
        return dest
