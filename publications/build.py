"""Render the publications to HTML and PDF in the Olive Grove design.

Each Markdown file becomes a page that reuses the brief's stylesheet and logo, then a PDF
printed with the Edge or Chrome already on the machine (as the briefs are). The portfolio
page is an HTML fragment wrapped the same way, without a PDF.

Run from the repository root: ``uv run --with markdown python publications/build.py``
"""

from __future__ import annotations

import sys
from pathlib import Path

import markdown

from maguta.briefs.html import CSS, FONTS
from maguta.briefs.pdf import print_pdf

HERE = Path(__file__).parent
LOGO = (HERE.parent / "assets/brand/maguta-logo-color.svg").read_text(encoding="utf-8")
DOCS = {  # source, title, print class
    "technical_report.md": ("Maguta: technical report", "report"),
    "policy_brief.md": ("Maguta: policy brief", "brief"),
}
PRINT_SIZE = {"report": "11.5pt", "brief": "8.8pt", "portfolio": "9pt"}  # type size on paper
EXTRA = """
main{ max-width:820px; }
h1{ font-size:2.4rem; margin:0 0 var(--space-2); }
h2{ font-size:1.5rem; margin:var(--space-5) 0 var(--space-2); }
h3{ font-size:1.15rem; margin:var(--space-3) 0 var(--space-1); }
ul, ol{ color:var(--ink-body); padding-left:1.2rem; margin:0 0 var(--space-2); }
li{ margin-bottom:4px; }
table{ margin:var(--space-2) 0 var(--space-3); }
code{ font-family:var(--font-mono); font-size:0.85em; background:var(--inset);
  border-radius:var(--radius-sm); padding:0 4px; }
.logo svg{ width:170px; height:auto; }
img{ max-width:100%; height:auto; display:block; margin:var(--space-3) 0 var(--space-1); }
em{ color:var(--ink-muted); }
@media print{
  .report h2{ break-after:avoid; }
  .report table, .report li{ break-inside:avoid; }
}
"""


def page(body: str, title: str, kind: str) -> str:
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="stylesheet" href="{FONTS}">
<style>{CSS}{EXTRA}@media print{{ html{{ font-size:{PRINT_SIZE[kind]}; }} }}</style>
</head>
<body class="{kind}">
<main>
<div class="logo">{LOGO}</div>
{body}
</main>
</body>
</html>
"""


def main() -> None:
    body = (HERE / "portfolio.body.html").read_text(encoding="utf-8")
    portfolio = HERE / "portfolio.html"
    wrapped = page(body, "Maguta: portfolio", "portfolio")
    portfolio.write_text(wrapped, encoding="utf-8", newline="\n")
    print(f"wrote {portfolio.name}", file=sys.stdout)
    for name, (title, kind) in DOCS.items():
        source = HERE / name
        if not source.exists():
            continue
        body = markdown.markdown(source.read_text(encoding="utf-8"), extensions=["tables"])
        html = HERE / name.replace(".md", ".html")
        html.write_text(page(body, title, kind), encoding="utf-8", newline="\n")
        pdf = print_pdf(html, html.with_suffix(".pdf"))
        print(f"wrote {html.name}, {pdf.name}", file=sys.stdout)


if __name__ == "__main__":
    main()
