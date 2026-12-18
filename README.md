# ZAIDEX

**ONE TOOL. EVERY FORMAT.**
*DESIGNED FOR SPEED. BUILT BY AN ENGINEER.*

An offline, open-source file converter for **Windows 10/11** (also runs on Linux/macOS). Drop files in, press one button, get the
result next to the original. **Nothing is uploaded anywhere, and nothing else needs to be installed** — no Office, no LibreOffice,
no Pandoc, no separate FFmpeg.

Developer: **ZAID** · ENGINEERED BY ZAID
Telegram: [t.me/zaiod](https://t.me/zaiod) · Instagram: [@its_zai.d](https://www.instagram.com/its_zai.d)

[العربية ↓](#الدليل-بالعربية)

## The window

A Dark Premium interface (background `#0B1020`, surface `#11182A`, purple `#8B5CF6`, blue `#3B82F6`, cyan `#22D3EE`; light theme available).

**Sidebar:** Home · Documents · PDF Tools · Image Studio · Audio Tools · Video Tools · Compression & Archives · Batch Conversion ·
Speech & Text · Utilities · History · Settings · About ZAIDEX. Every section opens a real page whose cards are shortcuts to things the engine
actually does; a card whose engine or optional package is missing is shown **disabled with the reason** (e.g. *Speech → Text* needs the optional
`faster-whisper`), never pretending to work.

* **Home** — logo, drop zone, quick tools, your recent operations (click one to reveal its result).
* **Documents / PDF Tools / Image Studio / Audio Tools / Video Tools / Compression & Archives / Speech & Text / Utilities** — pick a tool, choose the
  file(s) (the dialog is pre-filtered for that tool), choose the result, press the big button.
* **Batch Conversion** — add many files *or a whole folder*, pick a preset; or open the **batch queue** to give each file its own result,
  follow every status, retry what failed and save a CSV/text report. One failure never stops the rest.
* **History** — past jobs with **Undo** and a **privacy report**. **Settings** — language (English / العربية, real right-to-left layout), theme,
  **Reduce motion & effects**, component status, OCR language download, Explorer right-click menu. **About** — the identity and contact links
  (open in your browser).

**Interactive details, kept cheap:** a soft glow that follows the cursor, a slowly drifting purple/blue/cyan background, hover transitions and a
cursor spotlight on cards, a full-window drop overlay while dragging files, fades between pages, a gradient progress bar and success/error toasts.
How they stay light: the background is drawn from a quarter-size picture at ~8 frames/second; the glow is *one small widget that is moved*,
not a repaint of the window; cards animate only while hovered; no particles, no heavy blur, no 3D. Everything **pauses while a conversion runs, while
the window is inactive or minimised**, and **stops by itself if the interface thread starts lagging**. *Settings → Reduce motion & effects* turns
all of it off (static background, no glow, no animations).

## What it converts

| From | To |
|---|---|
| **Video** (MP4, MKV, MOV, WebM, AVI, WMV, FLV, MPG) | any other video format · **MP3 / M4A / WAV / FLAC / OGG / OPUS** · GIF · a picture (JPG/PNG) from any second |
| **Audio** (MP3, M4A, WAV, FLAC, OGG, OPUS, WMA, AAC, AIFF) | any other audio format |
| **GIF** | MP4 / WebM |
| **Images** (JPG, PNG, WebP, AVIF, TIFF, BMP, GIF, ICO; HEIC/RAW with optional packages) | each other · PDF · smaller · resized · background removed · enlarged |
| **PDF** | Word · text · Markdown · HTML · EPUB · ODT · pictures; merge, split, extract/reorder pages, rotate, remove password; scans via OCR |
| **Word (.docx), ODT, HTML, Markdown, TXT, EPUB** | PDF · DOCX · ODT · HTML · Markdown · TXT · EPUB (any to any) |
| **Excel (.xlsx), CSV, TSV** | CSV · XLSX · PDF · HTML · Markdown · Word |
| **PowerPoint (.pptx)** | PDF · PNG per slide · Word · Markdown · HTML · text |
| **Archives** (zip, tar, tar.gz, 7z) | extract (safely) · create zip / tar / tar.gz / 7z (7z can be password-protected) |

Also: **"at most 2 MB"** for images, PDF, video and audio (never faked), **remove hidden data** (EXIF/GPS, authors, tags) with a report, **OCR**
(Arabic, English and ~100 more languages → text, Word or searchable PDF), optional speech-to-text, presets, **watch a folder** (command line),
history with safe undo, an Explorer right-click menu, and a full command line (`zaidex --help`).

Arabic is first-class: letters are shaped and joined correctly in the PDFs ZAIDEX writes, right-to-left paragraphs/lists/tables in PDF, DOCX, HTML,
EPUB and ODT, mixed Arabic/English/numbers ordered correctly, Arabic Windows text files (cp1256) detected, Arabic PDFs read in reading order.

## Tools

| | |
|---|---|
| **PDF** | delete pages · split by ranges · page numbers · text or picture watermark · visual signature · password protection · extract pictures · compression level |
| **Pictures** | crop · rotate · flip · resize · watermark · thumbnails · size preview before saving |
| **Audio / video** | trim · change bitrate, sample rate, channels, codec, quality, frame rate, size · merge |
| **Every file** | ℹ shows its details (pages, dimensions, duration, hidden GPS data ...) |

Each file list has an **If the file exists** choice: keep both (default), skip, or replace (asks first).
The visual signature is a picture placed on the page; it is **not** a cryptographic digital signature.

## Studios (new)

Three workspaces with a live preview, drag and drop, a progress bar and a Cancel button. Nothing is uploaded anywhere.

| Studio | What it does |
|---|---|
| **OCR Studio** | Arabic + English text from pictures and scanned PDFs · see the source next to the text · correct it · save as TXT / Word / PDF / Markdown · make a **searchable PDF** |
| **Speech Studio** | audio or video → timed text in Arabic or English · correct the lines and times · save **SRT / VTT / TXT** · extract the audio track · models: bundled `small`, others downloaded from inside the program only when you agree |
| **PDF Studio** | drag pages into a new order · merge by dropping more PDFs or pictures · rotate, delete, extract, split · click the page to add text or a picture · page numbers · replace or delete existing text lines · **Undo / Redo** · the original is never overwritten |

PDF Studio replaces a text line by removing the old text and writing the new one in ZAIDEX's font, so the look can differ a little.
Text inside pictures or scanned pages is not editable there - use OCR Studio.
Command line: `zaidex model small` (download a speech model), `zaidex transcribe a.mp3 --to srt --language ar`.

## Install and run

**Windows:** run `ZAIDEX-Setup-2.2.0.exe` (built by the CI, see below). It contains FFmpeg and Tesseract (Arabic + English data), so it works
offline right away.

**From source** (Python 3.10+):
```
python -m pip install -r requirements.txt     # everything, including FFmpeg (inside imageio-ffmpeg)
python -m zaidex gui                          # the window
python -m zaidex --help                       # command line
python packaging/make_assets.py               # (re)generate the logo and icon files in assets/
```
OCR needs Tesseract: the installer includes it; from source install it yourself or drop a portable copy into `tools/`. OCR language data is
downloaded once, only when you ask (Settings, or `zaidex ocr-lang ara`).

**Upgrading from the earlier name (Satsuma):** the first start copies your old history and presets into the new ZAIDEX data folder; the old folder
is left untouched. The old `SATSUMA_HOME` variable is still understood; the new one is `ZAIDEX_HOME`.

## Command line (exit code 0 = all OK)
```
zaidex convert clip.mp4 --to mp3                  zaidex convert song.mp3 --to mp4
zaidex convert report.docx --to pdf               zaidex convert book.pdf --to epub
zaidex compress scan.pdf --size 2MB               zaidex ocr invoice.pdf --to pdf --lang ara+eng
zaidex pdf merge a.pdf b.pdf                      zaidex clean *.jpg        zaidex preset upload_1mb form.pdf
zaidex pdf delete a.pdf --pages 2,5-7             zaidex pdf watermark a.pdf --text DRAFT
zaidex pdf protect a.pdf --new-password "..."     zaidex edit photo.jpg --resize 800x --rotate 90
zaidex trim clip.mp4 --start 0:10 --end 0:30      zaidex merge a.mp3 b.mp3 --to mp3
zaidex info report.pdf                            zaidex convert a.png --to jpg --on-exists skip
zaidex watch C:\Users\me\Downloads --preset whatsapp_photo
zaidex formats file.docx   zaidex doctor   zaidex history / report 12 / undo 12   zaidex shell register
```

## Safety rules (enforced and tested)
The original is **never modified**; an existing file is **not overwritten** unless you choose *Replace* (default: `a.png`, `a (1).png`…), and even
then no input of the job or queue, and no result made in the same run, is replaced (Undo cannot bring an overwritten file back); a failed or
cancelled job **leaves no partial files**; undo removes only files ZAIDEX made; only `zaidex/net.py` may touch the network, and only to download OCR language data when you ask.

## Quality, honestly
* **Tested by the author (Linux, Python 3.12):** 300+ automated tests pass — real audio/video conversions with the bundled FFmpeg, size limits,
  Arabic shaping and ordering (also checked by eye on rendered pages), document round trips, PDF/PPTX/XLSX output, OCR in English, cancel/rollback,
  undo, "no network", the identity (exact texts, colours, links, icons, assets, build files) and the window's **logic** with a Qt stand-in
  (navigation of all 13 sections, every tool's settings, the batch queue, toasts, reduce-motion, overload guard, drag overlay, responsive rules).
* **Not run by the author:** Windows itself, the **real Qt window — so its look (colours, spacing, glow, animations) and its real CPU/GPU cost were
  never seen or measured**, the PyInstaller/Inno build, Arabic OCR on real scans, HEIC/RAW, rembg/whisper, 7z (needs `py7zr`). The GitHub Actions workflow runs the whole
  suite on Windows (3.10 and 3.12), drives the **real window headless and uploads screenshots of every page** (dark, light, narrow, Arabic), builds the
  `.exe` with the new icon and version info, smoke-tests it with no tools on PATH, then builds the installer. **Trust that result, and look at the
  screenshots, not this README.**
* **Known limits:** Word/PowerPoint → PDF is ZAIDEX's own renderer, not Word's (typical documents look right; exact fonts, text boxes, charts,
  SmartArt, tracked changes are not reproduced). PDF → Word/HTML rebuilds text, headings, bullets, tables and pictures; heavily designed pages are
  not pixel-perfect. Old formats (.doc, .xls, .ppt, .rtf, .ods, .odp, MOBI, RAR) are not supported — ZAIDEX says what to do instead. Fonts come from
  the computer (Segoe UI / Arial / Tahoma / DejaVu); CJK needs a CJK font. Size limits need a shrinkable format and are refused, not faked.

## Development
```
pip install -r requirements-dev.txt
python -m unittest discover -s tests -v
```
Layout: `zaidex/core.py` (actions, chains, safe finalising) · `zaidex/branding.py` (identity, logo and icon geometry) · `zaidex/convert/` (images, av,
pdfs, ocr, archives, metadata, **docs/** = document engine) · `zaidex/gui/` (`app.py` window, `sections.py` sidebar + tools, `widgets.py` effects,
`theme.py`, `choices.py`, `fields.py` tool settings, `batch_page.py`) · `zaidex/cli.py` · `tests/` · `assets/` · `packaging/` · `.github/workflows/ci.yml`. Licence: MIT; see
`THIRD_PARTY_NOTICES.md` (the installer contains GPL-built FFmpeg).

---

# الدليل بالعربية

**ZAIDEX** — **ONE TOOL. EVERY FORMAT.** — برنامج مفتوح المصدر لتحويل الملفات على **ويندوز 10 و11**، يعمل بالكامل على جهازك: **لا يرفع ملفاتك لأي موقع، ولا يحتاج
تثبيت أي برنامج آخر**. المطوّر: **ZAID** · تيليجرام: https://t.me/zaiod · إنستغرام: https://www.instagram.com/its_zai.d

**الواجهة:** تصميم داكن فاخر بالألوان `#0B1020` و`#11182A` والبنفسجي والأزرق والسماوي. قائمة جانبية: الرئيسية، المستندات، أدوات PDF، استوديو الصور، أدوات الصوت،
أدوات الفيديو، الضغط والأرشفة، التحويل الدفعي، الصوت والنص، أدوات مساعدة، السجل، الإعدادات، حول ZAIDEX. كل قسم يفتح صفحة حقيقية، وأي أداة لا يتوفر محرّكها تظهر
**معطّلة مع السبب** ولا تدّعي أنها تعمل. مؤثرات خفيفة: توهّج يتبع المؤشر، خلفية تتحرك ببطء، حركات عند المرور، طبقة عند سحب الملفات، إشعارات نجاح وخطأ.
وتتوقف المؤثرات أثناء التحويل وعند عدم نشاط النافذة، وتتوقف وحدها إن بدأ الجهاز يتباطأ، ويمكن إيقافها كليًا من **الإعدادات ← تقليل الحركة والمؤثرات**.

**الأدوات:** PDF (حذف صفحات، تقسيم بنطاقات، ترقيم، علامة مائية، توقيع مرئي، حماية بكلمة سر، استخراج الصور)، الصور (قص، تدوير، تغيير مقاس، علامة،
صور مصغّرة، معاينة الحجم)، الصوت والفيديو (قص، تغيير الإعدادات، دمج)، معلومات أي ملف (ℹ)، وقائمة دفعات لكل ملف فيها نتيجته. وإذا كان الملف موجودًا:
الاحتفاظ بالاثنين (الافتراضي) أو التخطي أو الاستبدال بعد التأكيد، ولا يُستبدل ملف أصلي أبدًا. التوقيع المرئي صورة على الصفحة وليس توقيعًا رقميًا.

**بصراحة:** الاختبارات الآلية (أكثر من 300) نجحت على لينكس، لكنني **لم أرَ النافذة الحقيقية ولم أقِس استهلاكها** للمعالج والذاكرة، ولم أجرّب ويندوز ولا بناء الـ`.exe`.
ملف GitHub Actions يفعل ذلك كله ويرفع **لقطات شاشة لكل الصفحات**؛ **اعتمد عليها لا على هذا الكلام**.
