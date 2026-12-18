# -*- mode: python ; coding: utf-8 -*-
# Build:  pyinstaller packaging/zaidex.spec --noconfirm --clean
# Produces dist/ZAIDEX/ZAIDEX.exe (window) and dist/ZAIDEX/zaidex-cli.exe (command line).
import os
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules

root = os.path.abspath(os.path.join(SPECPATH, ".."))
datas, binaries, hidden = [], [], []


def grab(module, data=True, libs=False, subs=False):
    """Collect a package's data/DLLs if it is installed (optional packages are simply skipped)."""
    try:
        __import__(module)
    except Exception:
        return
    if data:
        datas.extend(collect_data_files(module))
    if libs:
        binaries.extend(collect_dynamic_libs(module))
    if subs:
        hidden.extend(collect_submodules(module))


grab("pdfminer")                       # CMap tables used to read PDF text
grab("pdfplumber")
grab("docx")                           # default Word template
grab("pypdfium2", libs=True)
grab("pypdfium2_raw", libs=True)
grab("pikepdf", libs=True)
grab("imageio_ffmpeg")                 # the FFmpeg program
grab("reportlab")                      # fonts / resources used when writing PDFs
grab("pptx")
grab("openpyxl")
grab("markdown_it")
grab("pillow_heif", libs=True)
grab("pdf2docx", subs=True)
grab("faster_whisper")                 # includes the voice-activity model it ships with
grab("ctranslate2", libs=True)         # the speech engine itself
grab("tokenizers", libs=True)
grab("av", libs=True)                  # audio decoding used by faster-whisper
grab("onnxruntime", libs=True)
grab("huggingface_hub")
grab("rembg", subs=True)

assets = os.path.join(root, "assets")
if os.path.isdir(assets):
    datas.append((assets, "assets"))
tools = os.path.join(root, "tools")
if os.path.isdir(tools):
    datas.append((tools, "tools"))

a = Analysis([os.path.join(SPECPATH, "entry.py")], pathex=[root], binaries=binaries, datas=datas,
             hiddenimports=hidden, excludes=["tkinter", "matplotlib", "IPython", "pytest"], noarchive=False)
pyz = PYZ(a.pure)
icon = os.path.join(root, "assets", "zaidex.ico")          # made by packaging/make_assets.py
icon = icon if os.path.exists(icon) else None
version = os.path.join(SPECPATH, "version_info.txt")

gui = EXE(pyz, a.scripts, [], exclude_binaries=True, name="ZAIDEX", console=False, icon=icon, version=version, upx=False)
cli = EXE(pyz, a.scripts, [], exclude_binaries=True, name="zaidex-cli", console=True, icon=icon, version=version, upx=False)
coll = COLLECT(gui, cli, a.binaries, a.datas, strip=False, upx=False, name="ZAIDEX")
