"""Generate the ZAIDEX icon files from the geometry in zaidex/branding.py:  python packaging/make_assets.py"""
import sys
from pathlib import Path

root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(root))
from zaidex import branding  # noqa: E402

out = root / "assets"
out.mkdir(exist_ok=True)
logo = branding.render_logo(512)
logo.save(out / "zaidex-logo-512.png")
sizes = [(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (24, 24), (16, 16)]
branding.render_logo(256).save(out / "zaidex.ico", sizes=sizes)
(out / "zaidex-logo.svg").write_text(branding.logo_svg(), encoding="utf-8")
print("wrote", ", ".join(p.name for p in sorted(out.iterdir())))
