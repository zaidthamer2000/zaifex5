"""OCR Studio: see the source, extract the text, correct it, export it - or make a searchable PDF."""
from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QComboBox, QHBoxLayout, QLabel, QPlainTextEdit, QScrollArea

from .. import engines
from ..convert import ocr
from ..formats import kind_of
from ..model import ConversionError, Options
from ..util import data_dir
from .studio import StudioPage, pixmap, run_engine

LANGS = ("ara+eng", "ara", "eng")
PATTERN = "Images and PDF (*.pdf *.png *.jpg *.jpeg *.webp *.bmp *.tif *.tiff);;All files (*)"


class OcrPage(StudioPage):
    TEXT = {
        "en": {"title": "OCR Studio", "hint": "Arabic and English text from pictures and scanned PDFs, on this computer. "
                                              "Drop a file here, extract, correct the text, then export it.",
               "open": "Open file", "extract": "Extract text", "searchable": "Make searchable PDF", "copy": "Copy",
               "txt": "Save TXT", "docx": "Save Word", "pdf": "Save PDF", "md": "Save Markdown",
               "prev": "‹", "next": "›", "source": "SOURCE", "text": "TEXT (editable)",
               "none": "No file opened", "need": "Language data '{langs}' is not installed. Download it now (internet)?",
               "no_engine": "The OCR engine (Tesseract) was not found - reinstall ZAIDEX",
               "empty": "There is no text yet", "made": "Searchable PDF saved: {name}",
               "note": "Your corrections go into the exported text files, not into the searchable PDF's hidden layer."},
        "ar": {"title": "استوديو OCR", "hint": "استخراج النص العربي والإنجليزي من الصور وملفات PDF الممسوحة، على جهازك. "
                                              "أفلت ملفًا هنا، استخرج النص، صحّحه، ثم صدّره.",
               "open": "فتح ملف", "extract": "استخراج النص", "searchable": "إنشاء PDF قابل للبحث", "copy": "نسخ",
               "txt": "حفظ TXT", "docx": "حفظ Word", "pdf": "حفظ PDF", "md": "حفظ Markdown",
               "prev": "‹", "next": "›", "source": "المصدر", "text": "النص (قابل للتعديل)",
               "none": "لم يُفتح ملف", "need": "بيانات اللغة '{langs}' غير مثبتة. تنزيلها الآن (يحتاج إنترنت)؟",
               "no_engine": "محرّك OCR (Tesseract) غير موجود - أعد تثبيت ZAIDEX",
               "empty": "لا يوجد نص بعد", "made": "حُفظ PDF القابل للبحث: {name}",
               "note": "تصحيحاتك تدخل في ملفات النص المصدَّرة، لا في الطبقة المخفية لملف PDF القابل للبحث."},
    }

    def __init__(self, host):
        super().__init__(host)
        self.source = None
        self.password = None
        self.page = 0
        self.pages = 0
        top = QHBoxLayout()
        self.b_open = self.button(top, "open", self.open_dialog)
        self.lang_box = QComboBox()
        self.lang_box.addItems(list(LANGS))
        top.addWidget(self.lang_box)
        self.b_extract = self.button(top, "extract", self.extract, primary=True)
        self.b_search = self.button(top, "searchable", self.searchable)
        top.addStretch(1)
        self.layout_.addLayout(top)

        body = QHBoxLayout()
        left = self.column(body, "source")
        self.view = QLabel()
        self.view.setAlignment(Qt.AlignCenter)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self.view)
        left.addWidget(scroll, 1)
        nav = QHBoxLayout()
        self.b_prev = self.button(nav, "prev", lambda: self.show_page(self.page - 1), guard=False)
        self.page_label = QLabel("")
        nav.addWidget(self.page_label)
        self.b_next = self.button(nav, "next", lambda: self.show_page(self.page + 1), guard=False)
        nav.addStretch(1)
        left.addLayout(nav)
        right = self.column(body, "text")
        self.editor = QPlainTextEdit()
        self.editor.textChanged.connect(self._edited)
        right.addWidget(self.editor, 1)
        self.layout_.addLayout(body, 1)

        bottom = QHBoxLayout()
        self.exports = [self.button(bottom, k, lambda k=k: self.export(k)) for k in ("txt", "docx", "pdf", "md")]
        self.b_copy = self.button(bottom, "copy", self.copy)
        bottom.addStretch(1)
        self.layout_.addLayout(bottom)
        self.note = self.label("note", "Muted")
        self.note.setWordWrap(True)
        self.layout_.addWidget(self.note)
        self.add_status_row()
        self.retranslate("en")

    def column(self, body, key):
        from PySide6.QtWidgets import QVBoxLayout
        col = QVBoxLayout()
        col.addWidget(self.label(key))
        body.addLayout(col, 1)
        return col

    def refresh(self):
        super().refresh()
        ready = not self.busy and self.source is not None
        self.b_extract.setEnabled(ready)
        self.b_search.setEnabled(ready)
        self.b_prev.setEnabled(self.page > 0)
        self.b_next.setEnabled(self.page < self.pages - 1)
        has_text = bool(self.editor.toPlainText().strip()) and not self.busy
        for b in (*self.exports, self.b_copy):
            b.setEnabled(has_text)
        if self.source is None:
            self.view.setText(self.t("none"))

    def _edited(self):
        self.dirty = bool(self.editor.toPlainText().strip())
        self.refresh()

    # ------------------------------------------------------------------------------ source
    def open_dialog(self):
        path = self.pick("open", PATTERN)
        if path:
            self.open(path)

    def add(self, paths):
        if paths:
            self.open(Path(paths[0]))

    def open(self, path: Path):
        if self.busy:
            self.toast("info", self.t("busy"))
            return
        if kind_of(path) not in ("pdf", "image"):
            self.toast("error", self.t("wrong", name=path.name))
            return
        if not self.confirm_discard():
            return
        self.password = self.pdf_password(path)
        self.source, self.page, self.pages = path, 0, 0
        self.editor.setPlainText("")
        self.dirty = False
        self.show_page(0)

    def show_page(self, number: int):
        if self.source is None or number < 0 or (self.pages and number >= self.pages):
            return
        source, password = self.source, self.password

        def work(progress, cancel):
            from PIL import Image, ImageOps
            if kind_of(source) == "pdf":
                import pypdfium2 as pdfium
                from ..pdfstudio import _PDFIUM
                with _PDFIUM:
                    doc = pdfium.PdfDocument(str(source), password=password)
                    try:
                        p = doc[number]
                        picture = p.render(scale=600 / max(1.0, p.get_width())).to_pil()
                        return picture.convert("RGB"), len(doc)
                    finally:
                        doc.close()
            with Image.open(source) as im:
                picture = ImageOps.exif_transpose(im).convert("RGB")
            picture.thumbnail((700, 900))
            return picture, 1

        def shown(value):
            picture, count = value
            self.page, self.pages = number, count
            self.view.setPixmap(pixmap(picture))
            self.page_label.setText(f"{number + 1} / {count}")

        self.run(work, shown)

    # ------------------------------------------------------------------------------ OCR
    def _options(self, out_dir):
        """None if something is missing and the user did not agree to fetch it."""
        if not engines.available("tesseract"):
            self.toast("error", self.t("no_engine"))
            return None
        langs = self.lang_box.currentText()
        missing = [l for l in langs.split("+") if l not in ocr.installed_languages()]
        if missing and not self.confirm(self.t("need", langs="+".join(missing))):
            return None
        return Options(ocr_langs=langs, out_dir=out_dir, password=self.password, allow_download=bool(missing))

    def extract(self):
        if self.source is None or not self.confirm_discard():
            return
        out = Path(tempfile.mkdtemp(dir=self.temp))
        opts, source = self._options(out), self.source
        if opts is None:
            return

        def work(progress, cancel):
            result = run_engine([source], "ocr", "txt", opts, progress, cancel)
            return result.outputs[0].read_text(encoding="utf-8-sig")

        def shown(text):
            self.editor.setPlainText(text)
            self.dirty = bool(text.strip())

        self.run(work, shown)

    def searchable(self):
        if self.source is None:
            return
        clipboard = data_dir() / "clipboard"
        opts, source = self._options(None), self.source
        if opts is None:
            return
        if source.parent == clipboard:
            opts = opts.but(out_dir=Path.home() / "Documents")
        self.run(lambda progress, cancel: run_engine([source], "ocr", "pdf", opts, progress, cancel).outputs[0],
                 lambda out: self.toast("success", self.t("made", name=str(out))))

    # ------------------------------------------------------------------------------ export
    def copy(self):
        QApplication.clipboard().setText(self.editor.toPlainText())

    def export(self, fmt: str):
        text = self.editor.toPlainText()
        if not text.strip():
            self.toast("info", self.t("empty"))
            return
        stem = self.source.stem if self.source else "text"
        folder = self.source.parent if self.source else Path.home()
        dest = self.save_as(str(folder / f"{stem}_text.{fmt}"), f"{fmt.upper()} (*.{fmt})", self.source)
        if not dest:
            return
        if dest.suffix.lower() != f".{fmt}":
            dest = dest.with_name(dest.name + f".{fmt}")
        work_dir = Path(tempfile.mkdtemp(dir=self.temp))

        def work(progress, cancel):
            if fmt in ("txt", "md"):
                dest.write_text(text, encoding="utf-8-sig" if fmt == "txt" else "utf-8")
                return dest
            draft = work_dir / f"{stem}.txt"
            draft.write_text(text, encoding="utf-8")
            made = run_engine([draft], "convert", fmt, Options(out_dir=work_dir), progress, cancel).outputs[0]
            if not made.is_file():
                raise ConversionError("Export failed")
            shutil.copy(made, dest)
            return dest

        def saved(path):
            self.dirty = False
            self.toast("success", self.t("saved", name=path.name))

        self.run(work, saved)
