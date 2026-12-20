#!/usr/bin/env python3
"""Build NOCTURNE-iPhone.html from template.html + demo track/cover."""
import base64, pathlib
here = pathlib.Path(__file__).resolve().parent
demo = here.parent / "demo"
html = (here / "template.html").read_text(encoding="utf-8")
html = html.replace("__DEMO_MP3__", base64.b64encode(
    (demo / "Midnight Signal - Night Drive.mp3").read_bytes()).decode())
html = html.replace("__DEMO_COVER__", base64.b64encode(
    (demo / "cover.png").read_bytes()).decode())
(here / "NOCTURNE-iPhone.html").write_text(html, encoding="utf-8")
print("built", len(html))
