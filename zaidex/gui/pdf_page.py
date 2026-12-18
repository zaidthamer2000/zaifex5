"""PDF Studio: thumbnails you can drag into a new order, a live preview you can click, and undo/redo."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QSize, Signal
from PySide6.QtGui import QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QScrollArea, QSpinBox, QVBoxLayout, QWidget)
from PySide6.QtWidgets import QFileDialog

from ..formats import kind_of
from ..model import ConversionError
from ..pdfstudio import PdfSession
from .studio import StudioPage, pixmap

PATTERN = "PDF (*.pdf)"
ADD_PATTERN = "PDF and pictures (*.pdf *.png *.jpg *.jpeg *.webp *.bmp *.tif *.tiff)"
PICTURES = "Images (*.png *.jpg *.jpeg *.webp *.bmp *.tif *.tiff)"
PREVIEW_WIDTH, THUMB_WIDTH = 640, 110
NUMBER_AT = ("bottom-center", "bottom-right", "bottom-left", "top-center", "top-right", "top-left")


class PageStrip(QListWidget):
    reordered = Signal()

    def dropEvent(self, event):
        self.blockSignals(True)                    # the row change a drop causes must not start a reload
        try:
            super().dropEvent(event)
        finally:
            self.blockSignals(False)
        self.reordered.emit()


class PageView(QLabel):
    clicked = Signal(float, float)             # fractions of the page, from its top-left corner

    def mousePressEvent(self, event):
        w, h = max(1, self.width()), max(1, self.height())
        x, y = event.position().x() / w, event.position().y() / h
        if 0 <= x <= 1 and 0 <= y <= 1:
            self.clicked.emit(float(x), float(y))


class PdfPage(StudioPage):
    TEXT = {
        "en": {"title": "PDF Studio", "hint": "Drag pages to reorder them. Drop more PDFs or pictures to merge them in. "
                                             "The original file is never changed - save a copy when you are done.",
               "open": "Open PDF", "add": "Add / merge", "undo": "↶ Undo", "redo": "↷ Redo", "save": "Save as…",
               "pages": "PAGES", "preview": "PREVIEW", "left": "⟲ Rotate", "right": "⟳ Rotate", "up": "▲ Move up",
               "down": "▼ Move down", "delete": "Delete", "extract": "Extract…", "split": "Split…",
               "ranges": "Ranges, e.g. 1-3; 4-6  (empty = each page)", "text_tool": "ADD TEXT", "text_ph": "Text to add",
               "place_text": "Place text (click the page)", "image_tool": "ADD PICTURE",
               "place_image": "Choose & place (click the page)", "width": "% of page width", "numbers": "PAGE NUMBERS",
               "apply": "Add numbers", "edit": "EDIT EXISTING TEXT", "edit_ph": "New text for the selected line",
               "replace": "Replace line", "remove": "Delete line",
               "note": "New text uses ZAIDEX's font. Text inside pictures or scans cannot be edited - use OCR Studio.",
               "click": "Now click the page where it should go", "none": "Open a PDF to begin",
               "first": "Open a PDF first", "split_done": "Split into: {name}", "no_text": "No editable text here"},
        "ar": {"title": "استوديو PDF", "hint": "اسحب الصفحات لترتيبها. أفلت ملفات PDF أو صورًا أخرى لدمجها. "
                                              "الملف الأصلي لا يتغير - احفظ نسخة عند الانتهاء.",
               "open": "فتح PDF", "add": "إضافة / دمج", "undo": "↶ تراجع", "redo": "↷ إعادة", "save": "حفظ باسم…",
               "pages": "الصفحات", "preview": "المعاينة", "left": "⟲ تدوير", "right": "⟳ تدوير", "up": "▲ لأعلى",
               "down": "▼ لأسفل", "delete": "حذف", "extract": "استخراج…", "split": "تقسيم…",
               "ranges": "النطاقات مثل 1-3; 4-6 (فارغ = كل صفحة)", "text_tool": "إضافة نص", "text_ph": "النص المراد إضافته",
               "place_text": "ضع النص (انقر على الصفحة)", "image_tool": "إضافة صورة",
               "place_image": "اختر وضع (انقر على الصفحة)", "width": "% من عرض الصفحة", "numbers": "أرقام الصفحات",
               "apply": "إضافة الأرقام", "edit": "تعديل النص الموجود", "edit_ph": "النص الجديد للسطر المحدد",
               "replace": "استبدال السطر", "remove": "حذف السطر",
               "note": "النص الجديد يستعمل خط ZAIDEX. النص داخل الصور والممسوحات لا يُعدَّل - استعمل استوديو OCR.",
               "click": "انقر الآن على موضعه في الصفحة", "none": "افتح ملف PDF للبدء",
               "first": "افتح ملف PDF أولًا", "split_done": "قُسّم إلى: {name}", "no_text": "لا نص قابلًا للتعديل هنا"},
    }

    def __init__(self, host):
        super().__init__(host)
        self.session = None
        self.page = 0
        self.mode = None                        # None | "text" | "image"
        self.picture = None                     # picture waiting to be placed
        self.lines: list = []
        self.thumbs: dict = {}                  # revision path -> [PIL thumbnail]
        top = QHBoxLayout()
        self.b_open = self.button(top, "open", self.open_dialog)
        self.b_add = self.button(top, "add", self.add_dialog)
        self.b_undo = self.button(top, "undo", self.undo)
        self.b_redo = self.button(top, "redo", self.redo)
        top.addStretch(1)
        self.b_save = self.button(top, "save", self.save, primary=True)
        self.layout_.addLayout(top)

        body = QHBoxLayout()
        body.setSpacing(12)
        left = QVBoxLayout()
        left.addWidget(self.label("pages"))
        self.strip = PageStrip()
        self.strip.setIconSize(QSize(THUMB_WIDTH, int(THUMB_WIDTH * 1.42)))
        self.strip.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.strip.setDragDropMode(QAbstractItemView.InternalMove)
        self.strip.setFixedWidth(190)
        self.strip.reordered.connect(self.apply_order)
        self.strip.currentRowChanged.connect(self.go_to)
        left.addWidget(self.strip, 1)
        for keys in (("up", "down"), ("left", "right"), ("delete", "extract")):
            row = QHBoxLayout()
            for key in keys:
                self.button(row, key, {"up": lambda: self.move(-1), "down": lambda: self.move(1),
                                       "left": lambda: self.rotate(-90), "right": lambda: self.rotate(90),
                                       "delete": self.delete, "extract": self.extract}[key])
            left.addLayout(row)
        body.addLayout(left)

        middle = QVBoxLayout()
        middle.addWidget(self.label("preview"))
        self.view = PageView()
        self.view.clicked.connect(self.click)
        scroll = QScrollArea()
        scroll.setAlignment(Qt.AlignCenter)
        scroll.setWidget(self.view)
        middle.addWidget(scroll, 1)
        body.addLayout(middle, 1)

        panel = QWidget()
        tools = QVBoxLayout(panel)
        self.text_edit = QLineEdit()
        self.size_box = QSpinBox()
        self.size_box.setRange(6, 144)
        self.size_box.setValue(16)
        self.color_edit = QLineEdit()
        self.color_edit.setText("#111111")
        card = self.card(tools, "text_tool")
        card.addWidget(self.text_edit)
        row = QHBoxLayout()
        row.addWidget(self.size_box)
        row.addWidget(self.color_edit)
        card.addLayout(row)
        self.b_text = self.button(card, "place_text", self.arm_text)
        card = self.card(tools, "image_tool")
        self.width_box = QSpinBox()
        self.width_box.setRange(5, 100)
        self.width_box.setValue(30)
        row = QHBoxLayout()
        row.addWidget(self.width_box)
        row.addWidget(self.label("width", "Muted"))
        card.addLayout(row)
        self.b_image = self.button(card, "place_image", self.arm_image)
        card = self.card(tools, "edit")
        self.line_list = QListWidget()
        self.line_list.setMinimumHeight(130)
        self.line_list.currentRowChanged.connect(self.pick_line)
        card.addWidget(self.line_list)
        self.line_edit = QLineEdit()
        card.addWidget(self.line_edit)
        row = QHBoxLayout()
        self.b_replace = self.button(row, "replace", lambda: self.replace_line(self.line_edit.text()))
        self.b_remove = self.button(row, "remove", lambda: self.replace_line(""))
        card.addLayout(row)
        note = self.label("note", "Muted")
        note.setWordWrap(True)
        card.addWidget(note)
        card = self.card(tools, "numbers")
        self.number_box = QComboBox()
        self.number_box.addItems(list(NUMBER_AT))
        self.number_format = QLineEdit()
        self.number_format.setText("{n}")
        card.addWidget(self.number_box)
        card.addWidget(self.number_format)
        self.b_numbers = self.button(card, "apply", self.numbers)
        card = self.card(tools, "split")
        self.split_edit = QLineEdit()
        card.addWidget(self.split_edit)
        self.b_split = self.button(card, "split", self.split)
        tools.addStretch(1)
        side = QScrollArea()
        side.setWidgetResizable(True)
        side.setWidget(panel)
        side.setFixedWidth(300)
        side.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        body.addWidget(side)
        self.layout_.addLayout(body, 1)
        self.add_status_row()
        for keys, fn in (("Ctrl+Z", self.undo), ("Ctrl+Y", self.redo), ("Ctrl+S", self.save), ("Delete", self.delete)):
            shortcut = QShortcut(QKeySequence(keys), self.strip if keys == "Delete" else self)
            shortcut.setContext(Qt.WidgetWithChildrenShortcut)
            shortcut.activated.connect(fn)
        self.retranslate("en")

    def card(self, layout, key) -> QVBoxLayout:
        frame = QFrame()
        frame.setObjectName("Card")
        box = QVBoxLayout(frame)
        box.addWidget(self.label(key))
        layout.addWidget(frame)
        return box

    def retranslate(self, lang):
        super().retranslate(lang)
        self.text_edit.setPlaceholderText(self.t("text_ph"))
        self.line_edit.setPlaceholderText(self.t("edit_ph"))
        self.split_edit.setPlaceholderText(self.t("ranges"))

    def refresh(self):
        super().refresh()
        ready = not self.busy and self.session is not None
        for w in self._controls:
            if w is not self.b_open and w is not self.b_add:
                w.setEnabled(ready)
        self.b_undo.setEnabled(ready and self.session.can_undo())
        self.b_redo.setEnabled(ready and self.session.can_redo())
        self.strip.setEnabled(not self.busy)
        self.line_list.setEnabled(not self.busy)
        if self.session is None:
            self.view.setText(self.t("none"))
            self.view.setMinimumSize(320, 200)

    @property
    def unsaved(self) -> bool:
        return self.session is not None and self.session.dirty

    def confirm_discard(self) -> bool:
        return not self.unsaved or self.confirm(self.t("discard"))

    # ------------------------------------------------------------------------------ open
    def open_dialog(self):
        path = self.pick("open", PATTERN)
        if path:
            self.open(path)

    def add_dialog(self):
        files = self.pick("add", ADD_PATTERN, many=True)
        if files:
            self.add(files)

    def add(self, paths):
        """Dropped or chosen files: the first PDF opens if nothing is open, everything else is merged in."""
        paths = [Path(p) for p in paths]
        if self.busy:
            self.toast("info", self.t("busy"))
            return
        good = [p for p in paths if kind_of(p) in ("pdf", "image")]
        if len(good) < len(paths):
            self.toast("error", self.t("wrong", name=next(p.name for p in paths if p not in good)))
        if not good:
            return
        if self.session is None:
            first = next((p for p in good if kind_of(p) == "pdf"), None)
            if first is None:
                self.toast("info", self.t("first"))
                return
            rest = [p for p in good if p != first]
            self.open(first, then=(lambda: self.merge(rest)) if rest else None)
        else:
            self.merge(good)

    def open(self, path: Path, then=None):
        if self.busy:
            self.toast("info", self.t("busy"))
            return
        if not self.confirm_discard():
            return
        password = self.pdf_password(path)

        def done(session):
            if self.session:
                self.session.close()
            self.session, self.page, self.thumbs, self.mode = session, 0, {}, None
            self.reload(then=then)

        self.run(lambda progress, cancel: PdfSession(path, password), done)

    def merge(self, files):
        passwords = [p for p in files if self.pdf_password(p) is not None]
        if passwords:                                    # merge needs readable files
            self.toast("error", self.t("wrong", name=passwords[0].name))
            return
        self.change(lambda s: s.insert(files))

    # ------------------------------------------------------------------------------ changes
    def change(self, operation, changed=None):
        """Run one edit in the background, then redraw. changed(old_thumbs) may reuse thumbnails."""
        session = self.session
        if session is None:
            self.toast("info", self.t("first"))
            return
        before = self.thumbs.get(session.current)

        def work(progress, cancel):
            operation(session)
            if changed and before:
                self.thumbs[session.current] = changed(before)

        self.run(work, lambda _none: self.reload())

    def reload(self, then=None):
        """Draw the thumbnails (only the missing ones), the preview and the text lines of the current page."""
        session = self.session
        self.page = max(0, min(self.page, session.page_count - 1))
        page = self.page
        cached = self.thumbs.get(session.current)

        def work(progress, cancel):
            images = list(cached) if cached and len(cached) == session.page_count else [None] * session.page_count
            for i, image in enumerate(images):
                if image is None:
                    if cancel.is_set():
                        break
                    images[i] = session.render(i, THUMB_WIDTH)
                    progress((i + 1) / len(images))
            return images, session.render(page, PREVIEW_WIDTH), session.lines(page)

        def done(value):
            images, preview, lines = value
            self.thumbs[session.current] = images
            self.fill_strip(images)
            self.show_preview(preview, lines)
            if then:
                then()

        self.run(work, done)

    def fill_strip(self, images):
        self.strip.blockSignals(True)
        self.strip.clear()
        for i, image in enumerate(images):
            item = QListWidgetItem(str(i + 1))
            if image is not None:
                item.setIcon(QIcon(pixmap(image)))
            item.setData(Qt.UserRole, i)
            self.strip.addItem(item)
        self.strip.setCurrentRow(self.page)
        self.strip.blockSignals(False)

    def show_preview(self, preview, lines):
        picture = pixmap(preview)
        self.view.setMinimumSize(0, 0)
        self.view.setPixmap(picture)
        self.view.setFixedSize(preview.width, preview.height)
        self.lines = lines
        self.line_list.blockSignals(True)
        self.line_list.clear()
        for line in lines:
            self.line_list.addItem(line.text)
        self.line_list.blockSignals(False)
        self.line_edit.setText("")
        self.line_edit.setEnabled(bool(lines))

    def go_to(self, row: int):
        if self.session and 0 <= row < self.session.page_count and row != self.page and not self.busy:
            self.page = row
            self.reload()

    def selected(self) -> list:
        rows = sorted(self.strip.row(item) for item in self.strip.selectedItems())
        return rows or ([self.page] if self.session else [])

    def apply_order(self):
        order = [self.strip.item(i).data(Qt.UserRole) for i in range(self.strip.count())]
        if self.session and sorted(order) == list(range(self.session.page_count)):
            self.page = order.index(self.page) if self.page in order else 0
            self.change(lambda s: s.reorder(order), changed=lambda old: [old[i] for i in order])

    def move(self, step: int):
        if not self.session:
            return
        target = self.page + step
        if not 0 <= target < self.session.page_count:
            return
        order = list(range(self.session.page_count))
        order[self.page], order[target] = order[target], order[self.page]
        self.page = target
        self.change(lambda s: s.reorder(order), changed=lambda old: [old[i] for i in order])

    def rotate(self, angle: int):
        rows = self.selected()
        self.change(lambda s: s.rotate(rows, angle),
                    changed=lambda old: [None if i in rows else t for i, t in enumerate(old)])

    def delete(self):
        rows = self.selected()
        self.change(lambda s: s.delete(rows), changed=lambda old: [t for i, t in enumerate(old) if i not in rows])

    def undo(self):
        if self.session and not self.busy and self.session.can_undo():
            self.session.undo()
            self.reload()

    def redo(self):
        if self.session and not self.busy and self.session.can_redo():
            self.session.redo()
            self.reload()

    def _only(self, page):
        return lambda old: [None if i == page else t for i, t in enumerate(old)]

    # ------------------------------------------------------------------------------ text and pictures
    def arm_text(self):
        if not self.text_edit.text().strip():
            self.toast("info", self.t("text_ph"))
            return
        self.mode = "text"
        self.status.setText(self.t("click"))

    def arm_image(self):
        picture = self.pick("place_image", PICTURES)
        if picture:
            self.picture, self.mode = picture, "image"
            self.status.setText(self.t("click"))

    def click(self, x: float, y: float):
        if not self.session or self.busy:
            return
        page, mode, self.mode = self.page, self.mode, None
        if mode == "text":
            text, size, color = self.text_edit.text(), self.size_box.value(), self.color_edit.text().strip()
            self.change(lambda s: s.add_text(page, x, y, text, size, color), changed=self._only(page))
        elif mode == "image":
            picture, width = self.picture, self.width_box.value() / 100
            self.change(lambda s: s.add_image(page, x, y, width, picture), changed=self._only(page))
        else:
            for i, line in enumerate(self.lines):          # click a line to edit it
                left, top, right, bottom = line.box
                if left - 0.01 <= x <= right + 0.01 and top - 0.005 <= y <= bottom + 0.005:
                    self.line_list.setCurrentRow(i)
                    self.pick_line(i)
                    break

    def pick_line(self, row: int):
        if 0 <= row < len(self.lines):
            self.line_edit.setText(self.lines[row].text)

    def replace_line(self, text: str):
        row, page = self.line_list.currentRow(), self.page
        if not 0 <= row < len(self.lines):
            self.toast("info", self.t("no_text"))
            return
        self.change(lambda s: s.replace_line(page, row, text), changed=self._only(page))

    def numbers(self):
        position, fmt = NUMBER_AT[max(0, self.number_box.currentIndex())], self.number_format.text() or "{n}"
        self.change(lambda s: s.apply_tool("pdf_numbers", pn_position=position, pn_format=fmt))

    # ------------------------------------------------------------------------------ output
    def extract(self):
        rows = self.selected()
        if not self.session:
            return
        source = self.session.source
        dest = self.save_as(str(source.with_name(f"{source.stem}_pages.pdf")), PATTERN)
        if dest:
            session = self.session
            self.run(lambda p, c: session.extract(rows, dest),
                     lambda out: self.toast("success", self.t("saved", name=out.name)))

    def split(self):
        if not self.session:
            return
        folder = QFileDialog.getExistingDirectory(self, self.t("split"), str(self.session.source.parent))
        if folder:
            session, spec = self.session, self.split_edit.text()
            self.run(lambda p, c: session.split(spec, Path(folder)),
                     lambda out: self.toast("success", self.t("split_done", name=out.name)))

    def save(self):
        if not self.session or self.busy:
            return
        source = self.session.source
        dest = self.save_as(str(source.with_name(f"{source.stem}_edited.pdf")), PATTERN, source)
        if dest:
            session = self.session
            self.run(lambda p, c: session.save(dest),
                     lambda out: self.toast("success", self.t("saved", name=out.name)))

    def stop(self):
        super().stop()
        if self.session:
            self.session.close()
            self.session = None
