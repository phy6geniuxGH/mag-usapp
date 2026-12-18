"""Render the proposal Markdown files to PDF with the redrawn diagrams.

Usage: python docs/build_proposal_pdf.py
Writes docs/Mag-usapp_Proposal.pdf, docs/Mag-usapp_Proposal_Full.pdf and the one-page docs/Mag-usapp_Try_It.pdf.
Needs the `markdown` package and Playwright with Chromium. Images are embedded as data URIs;
the collapsed Mermaid source sections are left out of the PDF.
"""

from __future__ import annotations

import base64
import re
from pathlib import Path

import markdown
from playwright.sync_api import sync_playwright

DOCS = Path(__file__).resolve().parent
FILES = {"PROPOSAL.md": ("Mag-usapp_Proposal.pdf", "proposal"),
         "PROPOSAL_FULL.md": ("Mag-usapp_Proposal_Full.pdf", "proposal"),
         "TRY_IT.md": ("Mag-usapp_Try_It.pdf", "try it")}

CSS = """
@page { size: A4; margin: 16mm 15mm 18mm 15mm; }
* { box-sizing: border-box; }
body { font-family: 'Geist', system-ui, sans-serif; color: #2d3142; font-size: 10pt; line-height: 1.5;
  background: #ffffff; margin: 0; }
h1, h2, h3, h4 { font-family: 'Instrument Serif', Georgia, serif; font-weight: 400; color: #2d3142;
  letter-spacing: -0.01em; line-height: 1.2; break-after: avoid; }
h1 { font-size: 24pt; margin: 0 0 8pt; }
h2 { font-size: 16pt; margin: 14pt 0 6pt; }
h3 { font-size: 12.5pt; margin: 14pt 0 4pt; }
h4 { font-size: 11pt; margin: 12pt 0 4pt; }
p, li { margin: 0 0 6pt; }
ul, ol { padding-left: 16pt; margin: 0 0 8pt; }
a { color: #2e5aa8; text-decoration: none; }
strong { font-weight: 600; }
code { font-family: 'Geist Mono', ui-monospace, monospace; font-size: 8.6pt; color: #2d3142;
  background: rgba(45,49,66,0.05); padding: 0 2pt; border-radius: 2pt; }
pre { background: rgba(45,49,66,0.04); padding: 8pt; border-radius: 4pt; white-space: pre-wrap; font-size: 8pt; }
pre code { background: none; padding: 0; }
blockquote { margin: 0 0 10pt; padding: 6pt 10pt; border-left: 2pt solid #bf4520; background: rgba(191,69,32,0.04);
  color: #4f5d75; }
blockquote p { margin: 0; }
table { width: 100%; border-collapse: collapse; margin: 6pt 0 10pt; font-size: 8.6pt; break-inside: auto; }
th, td { text-align: left; vertical-align: top; padding: 4pt 6pt; border-bottom: 0.6pt solid rgba(45,49,66,0.15); }
th { font-family: 'Geist Mono', monospace; font-size: 7.4pt; letter-spacing: 0.08em; text-transform: uppercase;
  color: #4f5d75; font-weight: 500; border-bottom: 0.9pt solid rgba(45,49,66,0.35); }
tr { break-inside: avoid; }
img { display: block; max-width: 100%; margin: 6pt auto 4pt; break-inside: avoid; }
p:has(> img) { break-inside: avoid; margin-bottom: 2pt; }
em { color: #4f5d75; }
hr { border: none; border-top: 0.6pt solid rgba(45,49,66,0.15); margin: 12pt 0; }
"""

FONTS = ("https://fonts.googleapis.com/css2?family=Instrument+Serif:ital@0;1"
         "&family=Geist:wght@400;500;600&family=Geist+Mono:wght@400;500&display=swap")


def to_html(md_path: Path) -> str:
    text = md_path.read_text(encoding="utf-8")
    text = re.sub(r"\n<details>.*?</details>\n", "\n", text, flags=re.DOTALL)  # editable Mermaid source: not for print

    def embed(m: re.Match[str]) -> str:
        img = DOCS / m.group(2)
        data = base64.b64encode(img.read_bytes()).decode()
        return f"![{m.group(1)}](data:image/png;base64,{data})"

    # GitHub accepts a list right after a paragraph line; Python-Markdown needs a blank line first.
    item = re.compile(r"[ \t]*(?:[-*+]|\d+\.)[ \t]")
    lines = text.split("\n")
    text = "\n".join(line + ("\n" if line.strip() and not item.match(line) and i + 1 < len(lines)
                             and item.match(lines[i + 1]) else "") for i, line in enumerate(lines))
    text = re.sub(r"!\[([^\]]*)\]\((diagrams/[^)]+\.png)\)", embed, text)
    body = markdown.markdown(text, extensions=["tables", "fenced_code", "sane_lists"])
    title = text.splitlines()[0].lstrip("# ").strip()
    return (f'<!DOCTYPE html><html lang="en"><head><meta charset="UTF-8"><title>{title}</title>'
            f'<link href="{FONTS}" rel="stylesheet"><style>{CSS}</style></head><body>{body}</body></html>')


def main() -> None:
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        for md, (pdf, label) in FILES.items():
            page.set_content(to_html(DOCS / md), wait_until="networkidle")
            page.evaluate("document.fonts.ready")
            page.pdf(path=str(DOCS / pdf), format="A4", print_background=True, display_header_footer=True,
                     header_template="<span></span>",
                     footer_template='<div style="font-size:7pt;width:100%;text-align:center;color:#4f5d75;">'
                                     f'Mag-usa₱₱ {label} · <span class="pageNumber"></span> / '
                                     '<span class="totalPages"></span></div>',
                     margin={"top": "16mm", "bottom": "18mm", "left": "15mm", "right": "15mm"})
            print(pdf)
        browser.close()


if __name__ == "__main__":
    main()
