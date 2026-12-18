"""The sidebar sections and the tools inside them - pure data, so it can be tested without Qt.

Every tool is a shortcut to something the engine really does. `tool_state()` checks that on the spot, so a tool whose
engine or optional package is missing is shown as unavailable instead of pretending to work.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from .. import core, presets


@dataclass(frozen=True)
class Tool:
    id: str
    icon: str
    title: tuple            # (English, Arabic)
    sub: tuple
    action: Optional[str] = None
    target: Optional[str] = None
    preset: Optional[str] = None
    exts: tuple = ()        # file types the tool works on (used for the file dialog and the availability check)
    multi: bool = False     # needs several files at once


@dataclass(frozen=True)
class Section:
    id: str
    icon: str
    title: tuple
    desc: tuple
    tools: tuple = ()
    extra: Optional[str] = None     # "folder": the section also offers "add a whole folder"


def T(id, icon, en, ar, sub_en, sub_ar, action=None, target=None, preset=None, exts=(), multi=False) -> Tool:
    return Tool(id, icon, (en, ar), (sub_en, sub_ar), action, target, preset, tuple(exts), multi)


IMG = ("jpg", "png", "webp", "bmp", "tiff", "gif", "avif", "heic")
VID = ("mp4", "mkv", "mov", "webm", "avi", "wmv", "flv", "mpg")
AUD = ("mp3", "wav", "m4a", "flac", "ogg", "opus", "aac", "wma", "aiff")
DOCS = ("docx", "odt", "html", "md", "txt", "epub")

SECTIONS: tuple = (
    Section("home", "home", ("Home", "الرئيسية"), ("Drop files and go", "أفلت الملفات وابدأ")),
    Section("documents", "documents", ("Documents", "المستندات"),
            ("Word, Markdown, HTML, EPUB, Excel and PowerPoint - converted on this computer.",
             "Word وMarkdown وHTML وEPUB وExcel وPowerPoint - تُحوَّل على جهازك."), (
        T("doc_pdf", "pdf", "Document → PDF", "مستند → PDF", "Word, ODT, HTML, Markdown, EPUB", "Word وODT وHTML وMarkdown وEPUB", "convert", "pdf", exts=DOCS),
        T("md_docx", "documents", "Markdown → Word", "Markdown → Word", "Write in Markdown, share as DOCX", "اكتب بـ Markdown وشارك DOCX", "convert", "docx", exts=("md",)),
        T("doc_epub", "documents", "Document → EPUB", "مستند → EPUB", "Make an e-book", "اصنع كتابًا إلكترونيًا", "convert", "epub", exts=("docx", "odt", "html", "md", "txt")),
        T("xls_pdf", "documents", "Excel → PDF", "Excel → PDF", "Tables as clean pages", "جداول كصفحات مرتبة", "convert", "pdf", exts=("xlsx", "csv", "tsv")),
        T("xls_csv", "documents", "Excel → CSV", "Excel → CSV", "One CSV per sheet, Arabic-safe", "ملف CSV لكل ورقة ويدعم العربية", "convert", "csv", exts=("xlsx",)),
        T("csv_xls", "documents", "CSV → Excel", "CSV → Excel", "Numbers become numbers", "الأرقام تصبح أرقامًا", "convert", "xlsx", exts=("csv", "tsv")),
        T("ppt_pdf", "documents", "PowerPoint → PDF", "PowerPoint → PDF", "One page per slide", "صفحة لكل شريحة", "convert", "pdf", exts=("pptx",)),
        T("ppt_png", "image", "PowerPoint → Pictures", "PowerPoint → صور", "A PNG for every slide", "صورة PNG لكل شريحة", "convert", "png", exts=("pptx",)),
    )),
    Section("pdf", "pdf", ("PDF Tools", "أدوات PDF"),
            ("Convert, merge, split, rotate, unlock and read scanned PDFs.",
             "حوّل وادمج وقسّم وأدر وافتح كلمة السر واقرأ الممسوحات ضوئيًا."), (
        T("pdf_docx", "documents", "PDF → Word", "PDF → Word", "Editable, Arabic-aware", "قابل للتعديل ويدعم العربية", "convert", "docx", exts=("pdf",)),
        T("pdf_img", "image", "PDF → Pictures", "PDF → صور", "A JPG for every page", "صورة JPG لكل صفحة", "convert", "jpg", exts=("pdf",)),
        T("pdf_txt", "documents", "PDF → Text", "PDF → نص", "Plain text, scans via OCR", "نص عادي والممسوحات بـ OCR", "convert", "txt", exts=("pdf",)),
        T("pdf_merge", "batch", "Merge PDFs", "دمج ملفات PDF", "Several files into one", "عدة ملفات في ملف واحد", "pdf_merge", exts=("pdf",), multi=True),
        T("pdf_split", "pdf", "Split into pages", "تقسيم إلى صفحات", "One file per page", "ملف لكل صفحة", "pdf_split", exts=("pdf",)),
        T("pdf_extract", "pdf", "Extract / reorder pages", "استخراج / ترتيب الصفحات", "e.g. 3-5, 1", "مثال: 3-5, 1", "pdf_extract", exts=("pdf",)),
        T("pdf_rotate", "pdf", "Rotate pages", "تدوير الصفحات", "90, 180 or 270 degrees", "90 أو 180 أو 270 درجة", "pdf_rotate", exts=("pdf",)),
        T("pdf_unlock", "pdf", "Remove password", "إزالة كلمة السر", "When you know the password", "عندما تعرف كلمة السر", "pdf_unlock", exts=("pdf",)),
        T("img_pdf", "pdf", "Pictures → PDF", "صور → PDF", "Many pictures, one PDF", "عدة صور في PDF واحد", "images_to_pdf", exts=IMG, multi=False),
        T("scan_pdf", "scan", "Scan → searchable PDF", "مسح → PDF قابل للبحث", "Reads Arabic and English", "يقرأ العربية والإنجليزية", "ocr", "pdf", exts=("pdf",) + IMG),
        T("pdf_small", "shrink", "Make PDF smaller", "تصغير PDF", "Up to a size you choose", "حتى حجم تختاره", "compress", exts=("pdf",)),
        T("pdf_delete", "cross", "Delete pages", "حذف صفحات", "Remove the pages you list", "احذف الصفحات التي تحددها", "pdf_delete", exts=("pdf",)),
        T("pdf_numbers", "documents", "Page numbers", "ترقيم الصفحات", "Choose place and format", "اختر الموضع والشكل", "pdf_numbers", exts=("pdf",)),
        T("pdf_watermark", "pdf", "Watermark", "علامة مائية", "Text or picture", "نص أو صورة", "pdf_watermark", exts=("pdf",)),
        T("pdf_sign", "check", "Sign", "توقيع", "A picture or your name", "صورة توقيع أو اسمك", "pdf_sign", exts=("pdf",)),
        T("pdf_protect", "clean", "Protect with password", "حماية بكلمة سر", "AES-256", "تشفير AES-256", "pdf_protect", exts=("pdf",)),
        T("pdf_images", "image", "Extract pictures", "استخراج الصور", "Pictures inside the PDF", "الصور الموجودة داخل الملف", "pdf_images", exts=("pdf",)),
    )),
    Section("image", "image", ("Image Studio", "استوديو الصور"),
            ("Convert, shrink, enlarge, clean and cut out backgrounds.",
             "حوّل وصغّر وكبّر ونظّف وأزل الخلفيات."), (
        T("to_jpg", "image", "To JPG", "إلى JPG", "Small and universal", "صغير ومتوافق مع الجميع", "convert", "jpg", exts=IMG),
        T("to_png", "image", "To PNG", "إلى PNG", "Lossless, keeps transparency", "بلا فقد ويحفظ الشفافية", "convert", "png", exts=IMG),
        T("to_webp", "image", "To WebP", "إلى WebP", "Modern and light", "حديث وخفيف", "convert", "webp", exts=IMG),
        T("img_small", "shrink", "Make smaller", "تصغير الحجم", "Choose a maximum size", "اختر حجمًا أقصى", "compress", exts=IMG),
        T("img_bg", "image", "Remove background", "إزالة الخلفية", "Cut-out with transparency", "قص مع شفافية", "remove_bg", exts=("jpg", "png", "webp")),
        T("img_up", "image", "Enlarge", "تكبير", "2×, 3× or 4×", "2× أو 3× أو 4×", "upscale", exts=IMG),
        T("img_clean", "clean", "Remove hidden data", "إزالة البيانات الخفية", "Location, camera, author", "الموقع والكاميرا والمؤلف", "strip_metadata", exts=IMG),
        T("img_wa", "image", "Photo for WhatsApp", "صورة للواتساب", "Light and private", "خفيفة وبلا بيانات خفية", preset="whatsapp_photo", exts=IMG),
        T("img_edit", "image", "Edit picture", "تعديل الصورة", "Crop, rotate, resize, watermark", "قص وتدوير وتغيير مقاس وعلامة", "image_edit", exts=IMG),
        T("img_thumb", "image", "Thumbnails", "صور مصغّرة", "Small copies", "نسخ صغيرة", "image_thumb", exts=IMG),
    )),
    Section("audio", "audio", ("Audio Tools", "أدوات الصوت"),
            ("Convert between audio formats and shrink recordings.",
             "حوّل بين الصيغ الصوتية وصغّر التسجيلات."), (
        T("to_mp3", "audio", "To MP3", "إلى MP3", "Works everywhere", "يعمل في كل مكان", "convert", "mp3", exts=AUD),
        T("to_wav", "audio", "To WAV", "إلى WAV", "Uncompressed", "بلا ضغط", "convert", "wav", exts=AUD),
        T("to_m4a", "audio", "To M4A", "إلى M4A", "Efficient AAC", "AAC فعّال", "convert", "m4a", exts=AUD),
        T("to_flac", "audio", "To FLAC", "إلى FLAC", "Lossless", "بلا فقد", "convert", "flac", exts=AUD),
        T("aud_small", "shrink", "Make smaller", "تصغير الحجم", "Choose a maximum size", "اختر حجمًا أقصى", "compress", exts=AUD),
        T("aud_clean", "clean", "Remove tags", "إزالة الوسوم", "Artist, title, comments", "الفنان والعنوان والتعليقات", "strip_metadata", exts=AUD),
        T("aud_trim", "audio", "Cut audio", "قص الصوت", "Keep the part you choose", "احتفظ بالجزء الذي تختاره", "trim", exts=AUD),
        T("aud_edit", "utilities", "Audio settings", "إعدادات الصوت", "Bitrate, sample rate, channels", "المعدل والعينة والقنوات", "reencode", exts=AUD),
        T("aud_merge", "batch", "Merge audio", "دمج ملفات صوتية", "Several files into one", "عدة ملفات في ملف واحد", "audio_merge", "mp3", exts=AUD, multi=True),
    )),
    Section("video", "video", ("Video Tools", "أدوات الفيديو"),
            ("Convert video, pull out the sound, make GIFs or shrink to a size.",
             "حوّل الفيديو واستخرج الصوت واصنع GIF أو صغّر الحجم."), (
        T("to_mp4", "video", "To MP4", "إلى MP4", "Plays everywhere", "يعمل في كل مكان", "convert", "mp4", exts=VID),
        T("vid_mp3", "audio", "Video → MP3", "فيديو → MP3", "Keep only the sound", "احتفظ بالصوت فقط", "convert", "mp3", exts=VID),
        T("to_webm", "video", "To WebM", "إلى WebM", "For the web", "للويب", "convert", "webm", exts=VID),
        T("to_gif", "video", "To GIF", "إلى GIF", "Short looping clips", "مقاطع قصيرة متكررة", "convert", "gif", exts=VID),
        T("vid_frame", "image", "Picture from video", "صورة من الفيديو", "A frame from any second", "لقطة من أي ثانية", "convert", "jpg", exts=VID),
        T("vid_small", "shrink", "Make smaller", "تصغير الحجم", "Choose a maximum size", "اختر حجمًا أقصى", "compress", exts=VID),
        T("vid_wa", "video", "Video for WhatsApp", "فيديو للواتساب", "About 15 MB", "حوالي 15 ميغابايت", preset="video_whatsapp", exts=VID),
        T("vid_clean", "clean", "Remove hidden data", "إزالة البيانات الخفية", "Tags and metadata", "الوسوم والبيانات الوصفية", "strip_metadata", exts=VID),
        T("vid_trim", "film", "Cut video", "قص الفيديو", "Keep the part you choose", "احتفظ بالجزء الذي تختاره", "trim", exts=VID),
        T("vid_edit", "utilities", "Video settings", "إعدادات الفيديو", "Size, codec, quality", "المقاس والترميز والجودة", "reencode", exts=VID),
        T("vid_merge", "batch", "Merge videos", "دمج مقاطع فيديو", "Several clips into one", "عدة مقاطع في ملف واحد", "video_merge", "mp4", exts=VID, multi=True),
    )),
    Section("compress", "archive", ("Compression & Archives", "الضغط والأرشفة"),
            ("Make files fit a size limit, create archives and open them safely.",
             "اجعل الملفات تناسب حدًا للحجم وأنشئ الأرشيفات وافتحها بأمان."), (
        T("cmp_any", "shrink", "Make it smaller", "تصغير الحجم", "Photos, PDFs, videos, audio", "صور وPDF وفيديو وصوت", "compress", exts=IMG + ("pdf",) + VID + AUD),
        T("cmp_1mb", "shrink", "Fit in 1 MB", "ضمن 1 ميغابايت", "Upload forms", "نماذج التقديم", preset="upload_1mb", exts=IMG + ("pdf",)),
        T("cmp_2mb", "shrink", "Fit in 2 MB", "ضمن 2 ميغابايت", "Upload forms", "نماذج التقديم", preset="upload_2mb", exts=IMG + ("pdf",)),
        T("zip", "archive", "Create ZIP", "إنشاء ZIP", "Files and folders", "ملفات ومجلدات", "archive", "zip", exts=IMG + ("pdf", "docx", "txt", "xlsx", "pptx", "csv", "mp3", "mp4")),
        T("targz", "archive", "Create TAR.GZ", "إنشاء TAR.GZ", "Common on Linux", "شائع على لينكس", "archive", "tar.gz", exts=IMG + ("pdf", "docx", "txt", "xlsx", "pptx", "csv", "mp3", "mp4")),
        T("sevenz", "archive", "Create 7Z", "إنشاء 7Z", "Strong compression", "ضغط قوي", "archive", "7z", exts=IMG + ("pdf", "docx", "txt", "xlsx", "pptx", "csv", "mp3", "mp4")),
        T("extract", "archive", "Extract archive", "فك الأرشيف", "ZIP, TAR, 7Z - safely", "ZIP وTAR و7Z - بأمان", "extract", exts=("zip", "tar", "gz", "tgz", "bz2", "xz", "7z")),
    )),
    Section("batch", "batch", ("Batch Conversion", "التحويل الدفعي"),
            ("Add many files or a whole folder, pick one preset, convert everything. Each file is handled on its own, so one "
             "failure never stops the rest.",
             "أضف ملفات كثيرة أو مجلدًا كاملًا، واختر إعدادًا جاهزًا، وحوّل الكل. كل ملف يُعالج مستقلًا فلا يوقف فشل ملف بقية الملفات."), (
        T("b_wa", "image", "Photos for WhatsApp", "صور للواتساب", "JPG, 1600 px, private", "JPG بعرض 1600 وخصوصية", preset="whatsapp_photo", exts=IMG),
        T("b_web", "image", "Web images", "صور للويب", "WebP, 2000 px", "WebP بعرض 2000", preset="web_image", exts=IMG),
        T("b_2mb", "shrink", "Fit each in 2 MB", "كل ملف ضمن 2 ميغابايت", "Images and PDFs", "صور وPDF", preset="upload_2mb", exts=IMG + ("pdf",)),
        T("b_mail", "shrink", "Email-sized (5 MB)", "بحجم البريد (5 ميغابايت)", "Images, PDFs, media", "صور وPDF ووسائط", preset="email_5mb", exts=IMG + ("pdf",) + VID + AUD),
        T("b_mp3", "audio", "Everything to MP3", "الكل إلى MP3", "Audio and video files", "ملفات صوت وفيديو", preset="to_mp3", exts=AUD + VID),
        T("b_pdf", "pdf", "Documents to PDF", "مستندات إلى PDF", "Word, Excel, PowerPoint…", "Word وExcel وPowerPoint…", preset="doc_to_pdf", exts=DOCS + ("xlsx", "pptx")),
        T("b_clean", "clean", "Remove hidden data", "إزالة البيانات الخفية", "Privacy clean-up", "تنظيف للخصوصية", preset="privacy_clean", exts=IMG + ("pdf",)),
    ), extra="folder"),
    Section("speech", "speech", ("Speech & Text", "الصوت والنص"),
            ("Read text from pictures and scans (Arabic included) and turn speech into text.",
             "اقرأ النص من الصور والممسوحات (والعربية مشمولة) وحوّل الكلام إلى نص."), (
        T("ocr_txt", "scan", "Picture / scan → Text", "صورة / مسح → نص", "OCR, Arabic and English", "OCR عربي وإنجليزي", "ocr", "txt", exts=("pdf",) + IMG),
        T("ocr_docx", "documents", "Picture / scan → Word", "صورة / مسح → Word", "Right-to-left aware", "يراعي الاتجاه من اليمين لليسار", "ocr", "docx", exts=("pdf",) + IMG),
        T("ocr_pdf", "scan", "Scan → searchable PDF", "مسح → PDF قابل للبحث", "Select and search the text", "حدّد النص وابحث فيه", "ocr", "pdf", exts=("pdf",) + IMG),
        T("stt_txt", "speech", "Speech → Text", "كلام → نص", "Optional offline model", "نموذج اختياري يعمل دون إنترنت", "transcribe", "txt", exts=AUD + VID),
        T("stt_srt", "speech", "Speech → Subtitles", "كلام → ترجمة SRT", "SRT for video players", "SRT لمشغلات الفيديو", "transcribe", "srt", exts=AUD + VID),
    )),
    Section("utilities", "utilities", ("Utilities", "أدوات مساعدة"),
            ("Small jobs: privacy clean-up, passwords, archives, enlarging.",
             "مهام صغيرة: تنظيف الخصوصية وكلمات السر والأرشيفات والتكبير."), (
        T("u_clean", "clean", "Remove hidden data", "إزالة البيانات الخفية", "Photos, PDFs, Office files, media", "صور وPDF وOffice ووسائط", "strip_metadata", exts=IMG + ("pdf", "docx", "xlsx", "pptx", "odt") + AUD + VID),
        T("u_unlock", "pdf", "Remove PDF password", "إزالة كلمة سر PDF", "When you know it", "عندما تعرفها", "pdf_unlock", exts=("pdf",)),
        T("u_extract", "archive", "Extract archive", "فك الأرشيف", "Safe against bad paths", "آمن ضد المسارات الخطرة", "extract", exts=("zip", "tar", "gz", "tgz", "bz2", "xz", "7z")),
        T("u_up", "image", "Enlarge image", "تكبير صورة", "Smooth 2×–4×", "تكبير ناعم 2×–4×", "upscale", exts=IMG),
        T("u_pdf", "pdf", "Pictures → one PDF", "صور → PDF واحد", "Keeps the order", "يحافظ على الترتيب", "images_to_pdf", exts=IMG),
    )),
    Section("history", "history", ("History", "السجل"), ("Past operations, privacy reports and undo", "العمليات السابقة وتقارير الخصوصية والتراجع")),
    Section("settings", "settings", ("Settings", "الإعدادات"), ("Language, theme, effects and components", "اللغة والمظهر والمؤثرات والمكوّنات")),
    Section("about", "about", ("About ZAIDEX", "حول ZAIDEX"), ("The developer and how to reach him", "المطوّر وطرق التواصل")),
)
BY_ID = {s.id: s for s in SECTIONS}
NAV_ORDER = tuple(s.id for s in SECTIONS)
TOOL_SECTIONS = tuple(s.id for s in SECTIONS if s.tools)


def _sample(tool: Tool) -> list:
    """Stand-in file names of the right kind (never already in the target format) to ask the engine about."""
    from ..formats import canon
    ext = next((e for e in tool.exts if canon(e) != canon(tool.target or "")), tool.exts[0] if tool.exts else "pdf")
    n = 2 if tool.multi else 1
    return [Path(f"sample{i}.{ext}") for i in range(n)]


def tool_state(tool: Tool) -> tuple:
    """('ready', '') or ('unavailable', reason) - decided by asking the engine what it can do right now."""
    if tool.preset:
        try:
            presets.find(tool.preset)
        except KeyError:
            return "unavailable", "preset missing"
        return "ready", ""
    for o in core.offers(_sample(tool)):
        if o.action == tool.action and o.target == tool.target:
            return ("ready", "") if o.available else ("unavailable", o.missing or "not available")
    if tool.action == "archive" and tool.target == "7z":
        return "unavailable", "py7zr"
    return "unavailable", "not offered"


TOOLS_BY_ID = {t.id: t for sec in SECTIONS for t in sec.tools}
HOME_TOOLS = ("vid_mp3", "pdf_docx", "doc_pdf", "to_webp", "cmp_any", "img_wa", "scan_pdf", "pdf_merge")


def file_filter(tool: Tool, lang: str = "en") -> str:
    """Qt file-dialog filter text for the tool, e.g. 'Supported files (*.pdf *.docx);;All files (*)'."""
    if not tool.exts:
        return "All files (*)"
    patterns = " ".join(f"*.{e}" for e in tool.exts)
    return f"{'الملفات المدعومة' if lang == 'ar' else 'Supported files'} ({patterns});;" + ("كل الملفات (*)" if lang == "ar" else "All files (*)")
