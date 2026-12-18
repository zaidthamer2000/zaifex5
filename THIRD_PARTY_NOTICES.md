# Third-party components

ZAIDEX's own code is MIT licensed. It uses the components below. Licences are summarised from each project's
published terms - **check each project before redistributing a bundle**.

| Component | Used for | Licence |
|---|---|---|
| Pillow | images | HPND (permissive) |
| pypdfium2 / PDFium | PDF rendering and text | Apache-2.0 / BSD-3 |
| pikepdf / qpdf | PDF editing | MPL-2.0 / Apache-2.0 |
| pdfplumber / pdfminer.six | PDF text layout | MIT |
| python-docx, python-pptx, openpyxl | Word / PowerPoint / Excel files | MIT |
| ReportLab | writing PDF pages | BSD |
| markdown-it-py, BeautifulSoup, lxml | Markdown / HTML / XML | MIT, MIT, BSD |
| py7zr | .7z archives | LGPL-2.1+ |
| PySide6 (Qt) | the window | LGPL-3.0 - keep Qt as dynamic libraries when you distribute |
| **FFmpeg** (static build inside `imageio-ffmpeg`) | audio and video | **GPL** build: the installer therefore contains GPL software (a separate program). Offer its source as the FFmpeg project describes. |
| faster-whisper, CTranslate2, tokenizers | speech to text engine | MIT, MIT, Apache-2.0 |
| PyAV (inside faster-whisper), onnxruntime | audio decoding, voice detection | BSD-3, MIT |
| **Whisper models** (Systran/faster-whisper-*, bundled `small`; others downloaded on request) | speech recognition | MIT (OpenAI Whisper weights) |
| **Tesseract** + tessdata (placed in `tools/` by the build) | text recognition | Apache-2.0 |

## Optional Python packages (not required, not bundled by default)

| Package | Licence note |
|---|---|
| pdf2docx (+ PyMuPDF) | GPL / AGPL. A program that **includes** them must follow the AGPL. ZAIDEX works without them. |
| rembg, onnxruntime | permissive; the AI **models** they download have their own terms |
| rawpy (LibRaw), pillow-heif (libheif) | see each project |

FFmpeg and Tesseract run as separate processes; ZAIDEX does not link against them.
