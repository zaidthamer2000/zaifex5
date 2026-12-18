"""The batch queue: many files, each with its own result, run by zaidex.batch.BatchSession."""
from __future__ import annotations

import threading
from pathlib import Path

from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QFileDialog, QHBoxLayout, QHeaderView, QLabel,
                               QMessageBox, QProgressBar, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout,
                               QWidget)

from .. import batch, branding, core
from ..model import Options
from ..util import human_size, size_of
from . import choices as ch

# only actions that work on ONE file with their default settings; the others need the fields of the main window
ROW_ACTIONS = {"convert", "compress", "strip_metadata", "ocr", "transcribe", "remove_bg", "upscale", "extract",
               "pdf_split", "pdf_rotate", "pdf_numbers", "pdf_images", "image_thumb"}

TEXT = {
    "en": {"title": "Batch queue", "hint": "Each file gets its own result. One failure never stops the rest.",
           "add": "Add files", "folder": "Add a folder…", "remove": "Remove selected", "clear": "Clear",
           "all": "Set for all…", "run": "Start", "retry": "Retry failed", "cancel": "Cancel",
           "report": "Save report", "open": "Open folder",
           "cols": ["File", "Size", "Result", "Status", "Details"], "next": "Next to the originals",
           "save_to": "Save to…", "rename": "Keep both", "skip": "Skip existing", "replace": "Replace",
           "ask": "Existing results will be overwritten (your originals never are). Undo cannot bring an "
                  "overwritten file back. Continue?", "busy": "A conversion is running…", "saved": "Report saved",
           "waiting": "Waiting", "running": "Working…", "done": "Done", "failed": "Failed",
           "cancelled": "Cancelled", "skipped": "Skipped",
           "sum": "{done} done · {failed} failed · {skipped} skipped · size {change:+d}%"},
    "ar": {"title": "قائمة الدفعات", "hint": "لكل ملف نتيجته. فشل ملف لا يوقف البقية.",
           "add": "إضافة ملفات", "folder": "إضافة مجلد…", "remove": "إزالة المحدد", "clear": "مسح",
           "all": "تطبيق على الكل…", "run": "ابدأ", "retry": "إعادة الفاشل", "cancel": "إلغاء",
           "report": "حفظ التقرير", "open": "فتح المجلد",
           "cols": ["الملف", "الحجم", "النتيجة", "الحالة", "التفاصيل"], "next": "بجانب الأصل",
           "save_to": "الحفظ في…", "rename": "الاحتفاظ بالاثنين", "skip": "تخطي الموجود", "replace": "استبدال",
           "ask": "سيُكتب فوق النتائج الموجودة (ملفاتك الأصلية لا تُستبدل). «التراجع» لا يستعيد ملفًا كُتب فوقه. متابعة؟",
           "busy": "هناك تحويل قيد العمل…", "saved": "حُفظ التقرير",
           "waiting": "في الانتظار", "running": "جارٍ…", "done": "تم", "failed": "فشل",
           "cancelled": "أُلغي", "skipped": "تُخطّي",
           "sum": "تم {done} · فشل {failed} · تُخطّي {skipped} · الحجم {change:+d}%"},
}


class _Runner(QThread):
    changed = Signal(int)
    progress = Signal(float, int, float)
    finished_run = Signal()

    def __init__(self, session, indices, parent=None):
        super().__init__(parent)
        self.session, self.indices = session, indices
        self.cancel = threading.Event()

    def run(self):
        try:
            self.session.run(self.indices, cancel=self.cancel,
                             progress=lambda overall, i, frac, msg: self.progress.emit(overall, i, frac),
                             on_item=lambda i, item: self.changed.emit(i))
        finally:
            self.finished_run.emit()


class BatchPage(QWidget):
    def __init__(self, window):
        super().__init__()
        self.host, self.lang = window, "en"
        self.items: list = []                 # batch.BatchItem
        self.row_choices: list = []           # [[Choice, ...] per item]
        self.boxes: list = []                 # one result combo per item
        self.runner = None
        self.session = None
        self.out_dir = None
        lay = QVBoxLayout(self)
        self.title, self.hint = QLabel(), QLabel()
        self.title.setObjectName("H1")
        self.hint.setObjectName("Muted")
        lay.addWidget(self.title)
        lay.addWidget(self.hint)
        top = QHBoxLayout()
        self.b_add = self._button(top, lambda: self.host.pick_files())
        self.b_folder = self._button(top, lambda: self.host.pick_folder())
        self.b_remove = self._button(top, self.remove_selected)
        self.b_clear = self._button(top, self.clear)
        self.all_box = QComboBox()
        self.all_box.currentIndexChanged.connect(lambda *_: self.apply_all())
        top.addWidget(self.all_box, 1)
        lay.addLayout(top)
        self.table = QTableWidget(0, 5)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.verticalHeader().setVisible(False)
        lay.addWidget(self.table, 1)
        where = QHBoxLayout()
        self.out_label = QLabel()
        self.out_label.setObjectName("Muted")
        where.addWidget(self.out_label, 1)
        self.b_out = self._button(where, self.pick_out)
        self.exists_box = QComboBox()
        self.exists_box.addItems(["rename", "skip", "replace"])
        where.addWidget(self.exists_box)
        lay.addLayout(where)
        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.summary_label = QLabel()
        self.summary_label.setObjectName("Muted")
        lay.addWidget(self.bar)
        lay.addWidget(self.summary_label)
        row = QHBoxLayout()
        self.b_run = self._button(row, self.run)
        self.b_run.setObjectName("Primary")
        self.b_retry = self._button(row, self.retry)
        self.b_cancel = self._button(row, self.cancel)
        self.b_report = self._button(row, self.save_report)
        self.b_open = self._button(row, self.open_folder)
        row.addStretch(1)
        lay.addLayout(row)
        self.retranslate("en")

    def _button(self, layout, fn):
        b = QPushButton()
        b.clicked.connect(lambda *_: fn())
        layout.addWidget(b)
        return b

    def t(self, key: str):
        return TEXT.get(self.lang, TEXT["en"])[key]

    @property
    def busy(self) -> bool:
        return self.runner is not None

    def retranslate(self, lang: str) -> None:
        self.lang = lang
        for widget, key in ((self.title, "title"), (self.hint, "hint"), (self.b_add, "add"),
                            (self.b_folder, "folder"), (self.b_remove, "remove"), (self.b_clear, "clear"),
                            (self.b_run, "run"), (self.b_retry, "retry"), (self.b_cancel, "cancel"),
                            (self.b_report, "report"), (self.b_out, "save_to"), (self.b_open, "open")):
            widget.setText(self.t(key))
        self.table.setHorizontalHeaderLabels(self.t("cols"))
        self.out_label.setText(str(self.out_dir) if self.out_dir else self.t("next"))
        current = max(0, self.exists_box.currentIndex())
        self.exists_box.clear()
        self.exists_box.addItems([self.t("rename"), self.t("skip"), self.t("replace")])
        self.exists_box.setCurrentIndex(current)
        self.row_choices = [self._choices(Path(it.sources[0])) for it in self.items]
        self._rebuild()

    # ------------------------------------------------------------------------------ the list
    def _choices(self, path: Path) -> list:
        found = ch.build_choices(core.offers([path]), [path], self.lang)
        return [c for c in found if c.action in ROW_ACTIONS]

    def add(self, paths) -> None:
        if self.busy:
            return
        known = {Path(it.sources[0]) for it in self.items}
        rejected = []
        for p in paths:
            if p in known:
                continue
            found = self._choices(p)
            if not found:
                rejected.append(p.name)
                continue
            known.add(p)
            self.items.append(batch.BatchItem([p], [core.Step(*found[0].key)]))
            self.row_choices.append(found)
        if rejected:
            self.host.toasts.show("error", ", ".join(rejected[:3]), 7000)
        self._rebuild()

    def remove_selected(self) -> None:
        if self.busy:
            return
        rows = sorted({i.row() for i in self.table.selectionModel().selectedRows()}, reverse=True)
        for r in rows:
            del self.items[r], self.row_choices[r]
        self._rebuild()

    def clear(self) -> None:
        if self.busy:
            return
        self.items, self.row_choices = [], []
        self._rebuild()

    def set_choice(self, row: int, index: int) -> None:
        if self.busy or not 0 <= index < len(self.row_choices[row]):
            return
        item = self.items[row]
        item.steps = [core.Step(*self.row_choices[row][index].key)]
        item.status, item.result = "waiting", None
        self._refresh(row)

    def apply_all(self) -> None:
        key = self.all_keys[self.all_box.currentIndex() - 1] if self.all_box.currentIndex() > 0 else None
        if not key or self.busy:
            return
        for row, found in enumerate(self.row_choices):
            keys = [c.key for c in found]
            if key in keys:                                    # files it does not fit keep their own choice
                self.boxes[row].setCurrentIndex(keys.index(key))
                self.set_choice(row, keys.index(key))

    @staticmethod
    def _label(choice) -> str:
        return f"→ {choice.label}" if choice.action == "convert" else choice.label

    def _rebuild(self) -> None:
        self.table.setRowCount(0)
        self.table.setRowCount(len(self.items))
        self.boxes = []
        everything = {}
        for row, (item, found) in enumerate(zip(self.items, self.row_choices)):
            self.table.setItem(row, 0, QTableWidgetItem(item.name))
            box = QComboBox()
            for c in found:
                box.addItem(self._label(c))
                everything.setdefault(c.key, self._label(c))
            keys = [c.key for c in found]
            step = (item.steps[0].action, item.steps[0].target)
            box.setCurrentIndex(keys.index(step) if step in keys else 0)
            box.currentIndexChanged.connect(lambda i, r=row: self.set_choice(r, i))
            self.table.setCellWidget(row, 2, box)
            self.boxes.append(box)
            self._refresh(row)
        self.all_keys = list(everything)
        self.all_box.blockSignals(True)
        self.all_box.clear()
        self.all_box.addItems([self.t("all")] + list(everything.values()))
        self.all_box.blockSignals(False)
        self._sync()

    def _refresh(self, row: int) -> None:
        item = self.items[row]
        source = Path(item.sources[0])
        size = human_size(size_of(source)) if source.exists() else ""
        made = [Path(o) for o in (item.result.outputs if item.result else []) if Path(o).exists()]
        if made:
            size += f" → {human_size(sum(size_of(o) for o in made))}"
        self.table.setItem(row, 1, QTableWidgetItem(size))
        self.table.setItem(row, 3, QTableWidgetItem(self.t(item.status)))
        message = QTableWidgetItem(item.message)
        message.setToolTip(item.message)
        self.table.setItem(row, 4, message)

    def _sync(self) -> None:
        idle = not self.busy
        for w in (self.b_add, self.b_folder, self.b_remove, self.b_clear, self.all_box, self.b_out, self.exists_box,
                  *self.boxes):
            w.setEnabled(idle)
        self.b_run.setEnabled(idle and any(it.status in ("waiting", "cancelled") for it in self.items))
        self.b_retry.setEnabled(idle and any(it.status == "failed" for it in self.items))
        self.b_cancel.setEnabled(not idle)
        self.b_report.setEnabled(idle and any(it.result for it in self.items))
        self.b_open.setEnabled(any(it.result and it.result.outputs for it in self.items))

    # ------------------------------------------------------------------------------ running
    def options(self) -> Options:
        mode = ("rename", "skip", "replace")[max(0, self.exists_box.currentIndex())]
        return Options(out_dir=self.out_dir, on_exists=mode)

    def pick_out(self) -> None:
        d = QFileDialog.getExistingDirectory(self, self.t("save_to"))
        self.out_dir = Path(d) if d else None
        self.out_label.setText(str(self.out_dir) if self.out_dir else self.t("next"))

    def run(self) -> None:
        self._start(("waiting", "cancelled"))

    def retry(self) -> None:
        self._start(("failed",))

    def _start(self, statuses: tuple) -> None:
        if self.busy:
            return
        if self.host.worker:
            self.host.toasts.show("info", self.t("busy"))
            return
        opts = self.options()
        if opts.on_exists == "replace" and QMessageBox.question(self, branding.APP_NAME,
                                                                self.t("ask")) != QMessageBox.Yes:
            return
        self.session = batch.BatchSession(self.items, opts)
        indices = self.session.indices(statuses)
        if not indices:
            return
        self.bar.setValue(0)
        self.summary_label.setText("")
        self.runner = _Runner(self.session, indices, self)
        self.runner.changed.connect(self._refresh)
        self.runner.progress.connect(self._progress)
        self.runner.finished_run.connect(self._finished)
        self._sync()
        self.host.effects.set_busy(True)
        self.runner.start()

    def _progress(self, overall: float, row: int, fraction: float) -> None:
        self.bar.setValue(int(overall * 100))
        if 0 <= row < len(self.items) and self.items[row].status == "running":
            self.table.setItem(row, 3, QTableWidgetItem(f"{self.t('running')} {int(fraction * 100)}%"))

    def open_folder(self) -> None:
        picked = [i.row() for i in self.table.selectionModel().selectedRows()]
        for i in picked + list(range(len(self.items))):
            result = self.items[i].result
            if result and result.outputs:
                self.host.reveal_output(result.outputs[0])
                return

    def _finished(self) -> None:
        self.runner.wait()
        self.runner = None
        self.host.effects.set_busy(False)
        s = self.session.summary()
        self.summary_label.setText(self.t("sum").format(done=s["done"], failed=s["failed"], skipped=s["skipped"],
                                                        change=s["change_percent"]))
        self._sync()

    def cancel(self) -> None:
        if self.runner:
            self.runner.cancel.set()

    def stop(self) -> None:
        """Window is closing."""
        if self.runner:
            self.runner.cancel.set()
            self.runner.wait(5000)

    def save_report(self) -> None:
        if not self.session:
            return
        name, _ = QFileDialog.getSaveFileName(self, self.t("report"), "zaidex-batch.csv",
                                              "CSV (*.csv);;Text (*.txt)")
        if not name:
            return
        try:
            if name.lower().endswith(".txt"):
                Path(name).write_text(self.session.report_text(), encoding="utf-8")
            else:
                self.session.report_csv(Path(name))
        except OSError as exc:
            self.host.toasts.show("error", str(exc), 7000)
            return
        self.host.toasts.show("success", self.t("saved"))
