"""Speech Studio: audio or video -> timed text you can correct, SRT/VTT/TXT export, and audio extraction."""
from __future__ import annotations

import tempfile
from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QHeaderView, QLabel, QTableWidget, QTableWidgetItem

from .. import engines, speech_models
from ..convert import ai
from ..formats import kind_of
from ..model import ConversionError, Options
from .studio import StudioPage, run_engine

PATTERN = ("Audio and video (*.mp3 *.wav *.m4a *.flac *.ogg *.opus *.aac *.wma *.aiff *.mp4 *.mkv *.mov *.webm "
           "*.avi *.wmv *.flv *.mpg);;All files (*)")
LANGUAGES = (None, "ar", "en")
MODELS = list(speech_models.SIZES)
AUDIO = ("mp3", "wav", "m4a", "flac")


class SpeechPage(StudioPage):
    TEXT = {
        "en": {"title": "Speech Studio", "hint": "Speech to text in Arabic and English, on this computer. Drop an audio "
                                                 "or video file, transcribe, correct the lines, export subtitles.",
               "open": "Open audio / video", "play": "▶ Play", "go": "Transcribe", "get": "Download model",
               "extract": "Extract audio", "srt": "Save SRT", "vtt": "Save VTT", "txt": "Save TXT",
               "auto": "Detect language", "ar": "Arabic", "en": "English", "none": "No file opened",
               "cols": ["Start", "End", "Text (editable)"], "installed": "installed", "size": "~{mb} MB",
               "need": "The '{name}' model (~{mb} MB) is not installed. Download it now (internet)?",
               "got": "Model '{name}' is ready", "no_module": "The speech engine (faster-whisper) is not in this copy",
               "bad_time": "Row {row}: write the time as 00:00:01,500 and make the end later than the start",
               "extracted": "Audio saved: {name}"},
        "ar": {"title": "استوديو الكلام", "hint": "تحويل الكلام العربي والإنجليزي إلى نص على جهازك. أفلت ملف صوت أو فيديو، "
                                                 "حوّله، صحّح الأسطر، ثم صدّر الترجمة.",
               "open": "فتح صوت / فيديو", "play": "▶ تشغيل", "go": "تحويل إلى نص", "get": "تنزيل النموذج",
               "extract": "استخراج الصوت", "srt": "حفظ SRT", "vtt": "حفظ VTT", "txt": "حفظ TXT",
               "auto": "كشف اللغة", "ar": "العربية", "en": "الإنجليزية", "none": "لم يُفتح ملف",
               "cols": ["البداية", "النهاية", "النص (قابل للتعديل)"], "installed": "مثبّت", "size": "~{mb} م.ب",
               "need": "النموذج '{name}' (~{mb} م.ب) غير مثبت. تنزيله الآن (يحتاج إنترنت)؟",
               "got": "النموذج '{name}' جاهز", "no_module": "محرّك الكلام (faster-whisper) غير موجود في هذه النسخة",
               "bad_time": "السطر {row}: اكتب الوقت بالشكل 00:00:01,500 واجعل النهاية بعد البداية",
               "extracted": "حُفظ الصوت: {name}"},
    }

    def __init__(self, host):
        super().__init__(host)
        self.source = None
        top = QHBoxLayout()
        self.b_open = self.button(top, "open", self.open_dialog)
        self.b_play = self.button(top, "play", self.play, guard=False)
        self.name = QLabel("")
        self.name.setObjectName("Muted")
        top.addWidget(self.name, 1)
        self.format_box = QComboBox()
        self.format_box.addItems(list(AUDIO))
        top.addWidget(self.format_box)
        self.b_extract = self.button(top, "extract", self.extract_audio)
        self.layout_.addLayout(top)
        row = QHBoxLayout()
        self.lang_box, self.model_box = QComboBox(), QComboBox()
        row.addWidget(self.lang_box)
        row.addWidget(self.model_box)
        self.b_get = self.button(row, "get", self.download_model)
        row.addStretch(1)
        self.b_go = self.button(row, "go", self.transcribe, primary=True)
        self.layout_.addLayout(row)
        self.table = QTableWidget(0, 3)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.verticalHeader().setVisible(False)
        self.table.itemChanged.connect(lambda *_: self._edited())
        self.layout_.addWidget(self.table, 1)
        bottom = QHBoxLayout()
        self.exports = [self.button(bottom, k, lambda k=k: self.export(k)) for k in ("srt", "vtt", "txt")]
        bottom.addStretch(1)
        self.layout_.addLayout(bottom)
        self.add_status_row()
        self.retranslate("en")

    def retranslate(self, lang):
        super().retranslate(lang)
        language = max(0, self.lang_box.currentIndex())
        self.lang_box.clear()
        self.lang_box.addItems([self.t("auto"), self.t("ar"), self.t("en")])
        self.lang_box.setCurrentIndex(language)
        self.table.setHorizontalHeaderLabels(self.t("cols"))
        self.list_models()

    def list_models(self):
        have = speech_models.installed()
        current = self.model_box.currentIndex()
        if current < 0:                                   # first time: an installed model, best default first
            current = MODELS.index(next((m for m in ("small", "base", "medium", "large-v3", "tiny") if m in have),
                                        "small"))
        self.model_box.clear()
        self.model_box.addItems([f"{m} · " + (self.t("installed") if m in have else
                                              self.t("size", mb=speech_models.SIZES[m])) for m in MODELS])
        self.model_box.setCurrentIndex(current)

    @property
    def model(self) -> str:
        return MODELS[max(0, self.model_box.currentIndex())]

    def refresh(self):
        super().refresh()
        ready = not self.busy and self.source is not None
        self.b_go.setEnabled(ready)
        self.b_play.setEnabled(self.source is not None)
        self.b_extract.setEnabled(ready)
        for b in self.exports:
            b.setEnabled(not self.busy and self.table.rowCount() > 0)
        self.name.setText(self.source.name if self.source else self.t("none"))

    def _edited(self):
        self.dirty = True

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
        if kind_of(path) not in ("audio", "video"):
            self.toast("error", self.t("wrong", name=path.name))
            return
        if not self.confirm_discard():
            return
        self.source = path
        self.fill([])
        self.refresh()

    def play(self):
        if self.source:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.source)))

    def extract_audio(self):
        if self.source is None:
            return
        source, fmt = self.source, self.format_box.currentText()

        def work(progress, cancel):
            if source.suffix.lower() == f".{fmt}":
                raise ConversionError(f"The file is already {fmt.upper()}")
            return run_engine([source], "convert", fmt, Options(), progress, cancel).outputs[0]

        self.run(work, lambda out: self.toast("success", self.t("extracted", name=str(out))))

    # ------------------------------------------------------------------------------ transcription
    def download_model(self, then=None):
        name = self.model

        def work(progress, cancel):
            return speech_models.find(name) or speech_models.download(
                name, progress=lambda f: progress(f, f"{name}  {int(f * 100)}%"), cancel=cancel)

        def ready(_folder):
            self.list_models()
            self.toast("success", self.t("got", name=name))
            if then:
                then()

        self.run(work, ready)

    def transcribe(self):
        if self.source is None or self.busy:
            return
        if not engines.have_module("faster_whisper"):
            self.toast("error", self.t("no_module"))
            return
        name = self.model
        if speech_models.find(name) is None:
            if self.confirm(self.t("need", name=name, mb=speech_models.SIZES[name])):
                self.download_model(then=self.transcribe)
            return
        if not self.confirm_discard():
            return
        out = Path(tempfile.mkdtemp(dir=self.temp))
        opts = Options(out_dir=out, whisper_model=name, language=LANGUAGES[max(0, self.lang_box.currentIndex())])
        source = self.source

        def work(progress, cancel):
            result = run_engine([source], "transcribe", "srt", opts, progress, cancel)
            return ai.parse_srt(result.outputs[0].read_text(encoding="utf-8-sig"))

        def shown(segments):
            self.fill(segments)
            self.dirty = bool(segments)

        self.run(work, shown)

    def fill(self, segments):
        self.table.blockSignals(True)
        self.table.setRowCount(0)
        self.table.setRowCount(len(segments))
        for r, (start, end, text) in enumerate(segments):
            for c, value in enumerate((ai._clock(start, ","), ai._clock(end, ","), text)):
                self.table.setItem(r, c, QTableWidgetItem(value))
        self.table.blockSignals(False)
        self.dirty = False

    def segments(self) -> list:
        """The table as (start, end, text); raises ConversionError naming the row with a bad time."""
        out = []
        for r in range(self.table.rowCount()):
            start, end, text = (self.table.item(r, c).text() if self.table.item(r, c) else "" for c in range(3))
            try:
                a, b = ai.parse_clock(start), ai.parse_clock(end)
                if b < a:
                    raise ValueError
            except ValueError:
                raise ConversionError(self.t("bad_time", row=r + 1)) from None
            out.append((a, b, text))
        return out

    def export(self, fmt: str):
        try:
            content = ai.format_segments(self.segments(), fmt)
        except ConversionError as exc:
            self.toast("error", str(exc))
            return
        dest = self.save_as(str(self.source.with_suffix(f".{fmt}")), f"{fmt.upper()} (*.{fmt})", self.source)
        if not dest:
            return
        if dest.suffix.lower() != f".{fmt}":
            dest = dest.with_name(dest.name + f".{fmt}")
        dest.write_text(content, encoding="utf-8-sig" if fmt == "txt" else "utf-8")
        self.dirty = False
        self.toast("success", self.t("saved", name=dest.name))
