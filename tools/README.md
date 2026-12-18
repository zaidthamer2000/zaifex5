# tools/

The Windows installer places **Tesseract** (text recognition, with Arabic and English data) in this folder.
FFmpeg is not needed here: it comes inside the `imageio-ffmpeg` Python package.

When running from source you can also drop a portable `tesseract` folder here (with its `tessdata`), and ZAIDEX
will use it. It searches this folder, then PATH, then the usual install folders. Subfolders are searched too.
