"""The brief as one self-contained HTML page in the Olive Grove design system.

Every number is a focusable element; hovering or focusing it opens its lineage card: the
value and unit, indicator, period, place, method, the source snapshots it was derived from
and the provenance bundle of the run that produced it (or, for a derived figure, its rule
and the figures it counts). In print, the cards are hidden and each number carries a small
reference to the figure table at the end, so the PDF keeps the lineage.

Design: linen ground, Fraunces headings at weight 400, Figtree body, olive as the voice,
brass once (the bar under the headline figure), pastel cards with the leaf corner, no
shadows or gradients, sentence case. The logo is the colour version on linen and the
on dark version in dark mode.
"""

from __future__ import annotations

import html
from collections.abc import Sequence
from datetime import date
from importlib.metadata import version
from pathlib import Path
from typing import Any

from maguta.briefs.compose import Brief, Fig, Segment
from maguta.briefs.labels import indicator_label, source_label

BRAND = Path(__file__).resolve().parents[3] / "assets" / "brand"
FONTS = (
    "https://fonts.googleapis.com/css2?family=Fraunces:ital,opsz,wght@0,9..144,300..600;"
    "1,9..144,300..600&family=Figtree:wght@400;600&family=IBM+Plex+Mono&display=swap"
)
CARD_COLOURS = ("moss", "wheat", "heather")

CSS = """
:root{
  --linen:#EDEADC; --linen-soft:#F2F0E5; --surface:#FAF9F1; --panel:#E5E2D0;
  --inset:#E0DDCB; --stone:#D8D6C1; --bark:#B9B59C; --rule:#D6D3BF;
  --ink:#1E2010; --ink-body:#45482A; --ink-muted:#5C5E44;
  --olive:#636B2F; --olive-deep:#4D5325;
  --brass:#D0A549; --brass-deep:#7D6119;
  --moss:#BAC095; --wheat:#E8D29A; --heather:#D7CBDA; --on-pastel-body:#3A3D22;
  --font-serif: Fraunces, Georgia, "Times New Roman", serif;
  --font-sans: Figtree, "Helvetica Neue", Arial, sans-serif;
  --font-mono: "IBM Plex Mono", Menlo, Consolas, monospace;
  --space-1:8px; --space-2:16px; --space-3:24px; --space-5:40px; --space-7:56px;
  --radius-sm:6px; --radius-md:20px; --radius-leaf:64px;
  --leaf-corner: var(--radius-leaf) var(--radius-sm) var(--radius-leaf) var(--radius-sm);
}
@media (prefers-color-scheme: dark){
  :root{
    --linen:#2C3015; --linen-soft:#30351A; --surface:#363B1E; --panel:#3A3F22;
    --inset:#41462A; --rule:#4A4F2E;
    --ink:#F1EFE2; --ink-body:#D2D3BC; --ink-muted:#B4B795; --olive:#BAC095;
  }
  .logo--light{ display:none; } .logo--dark{ display:block; }
}
*{ box-sizing:border-box; }
body{ margin:0; background:var(--linen); color:var(--ink); font-family:var(--font-sans);
  font-size:1rem; line-height:1.5; }
main{ max-width:880px; margin:0 auto; padding:var(--space-7) var(--space-5); }
h1,h2,h3{ font-family:var(--font-serif); font-weight:400; letter-spacing:-0.02em;
  line-height:1.02; margin:0; }
h1{ font-size:3rem; } h2{ font-size:2.25rem; margin-bottom:var(--space-3); }
h1 em, h2 em{ color:var(--olive); font-style:italic; }
p{ color:var(--ink-body); margin:0 0 var(--space-2); max-width:68ch; }
a{ color:var(--olive); }
.label{ font:600 0.875rem/1.2 var(--font-sans); color:var(--olive); margin:0 0 var(--space-3); }
.logo{ width:200px; height:auto; display:block; margin-bottom:var(--space-7); }
.logo--dark{ display:none; }
.meta{ color:var(--ink-muted); font-size:0.875rem; margin-top:var(--space-3); }
header{ margin-bottom:var(--space-7); }
.stat{ font-family:var(--font-serif); font-weight:400; font-size:4.25rem; line-height:1;
  letter-spacing:-0.02em; color:var(--ink); margin:0; }
.stat::after{ content:""; display:block; width:80px; height:12px; background:var(--brass);
  margin-top:12px; }
.stat-caption{ color:var(--ink-muted); font-size:0.875rem; margin:var(--space-2) 0 var(--space-3); }
.headline{ font-size:1.125rem; color:var(--ink-body); }
.cards{ display:grid; grid-template-columns:repeat(3, minmax(0, 1fr)); gap:var(--space-5);
  margin:var(--space-7) 0; }
.card{ border-radius:var(--leaf-corner); padding:var(--space-5); color:#1E2010;
  display:flex; flex-direction:column; justify-content:flex-end; min-height:220px; }
.card--moss{ background:var(--moss); } .card--wheat{ background:var(--wheat); }
.card--heather{ background:var(--heather); }
.card h3{ font-size:1.25rem; font-weight:500; margin-bottom:var(--space-2); }
.card .value{ font-family:var(--font-serif); font-size:2.75rem; line-height:1;
  margin:0 0 var(--space-1); }
.card p{ color:var(--on-pastel-body); font-size:0.875rem; margin:0; }
section{ padding:var(--space-5) 0; border-top:1px solid var(--rule); }
blockquote{ margin:0 0 var(--space-3); padding:var(--space-5); background:var(--surface);
  border-radius:var(--radius-md); color:var(--ink-body); }
blockquote p{ margin:0 0 var(--space-2); }
.attribution{ color:var(--ink-muted); font-size:0.875rem; margin:0; }
.rows{ list-style:none; padding:0; margin:0; }
.rows li{ display:flex; gap:var(--space-3); padding:var(--space-2) 0;
  border-bottom:1px solid var(--rule); color:var(--ink-body); }
.numeral{ font-family:var(--font-serif); font-weight:300; font-style:italic; color:var(--olive);
  font-size:1.5rem; line-height:1.1; min-width:2.2rem; }
.fig{ position:relative; color:var(--olive); border-bottom:1px dotted currentColor;
  cursor:help; white-space:nowrap; outline-offset:2px; }
.card .fig{ color:#1E2010; }
.ref{ display:none; }
.lineage{ display:none; position:absolute; z-index:10; left:0; top:calc(100% + 8px);
  width:340px; white-space:normal; background:var(--surface); color:var(--ink);
  border-radius:var(--radius-md); padding:var(--space-3); font:400 0.8125rem/1.35 var(--font-sans);
  text-align:left; border:1px solid var(--rule); }
.fig:hover .lineage, .fig:focus .lineage, .fig:focus-within .lineage{ display:block; }
.lineage .id{ font-family:var(--font-mono); font-size:0.75rem; color:var(--ink-muted); }
.lineage .rows-l{ display:block; margin-top:var(--space-1); }
.lineage .row{ display:flex; gap:var(--space-2); padding:6px 0; border-top:1px solid var(--rule); }
.lineage .term{ min-width:84px; flex:none; color:var(--ink-muted); }
.lineage .id{ display:block; }
.stat .fig{ color:var(--ink); }
.need{ font-family:var(--font-serif); font-size:2rem; line-height:1.15; letter-spacing:-0.01em;
  color:var(--ink); margin:0 0 var(--space-5); max-width:30ch; }
.need .fig{ color:var(--olive); }
.card h3, .card p{ overflow-wrap:anywhere; }
.chip{ font-family:var(--font-mono); font-size:0.75rem; background:var(--inset);
  border-radius:var(--radius-sm); padding:1px 6px; }
table{ width:100%; border-collapse:collapse; font-size:0.8125rem; }
th, td{ text-align:left; padding:6px 8px 6px 0; border-bottom:1px solid var(--rule);
  vertical-align:top; color:var(--ink-body); }
th{ font-weight:600; color:var(--ink); }
td.mono, .mono{ font-family:var(--font-mono); font-size:0.75rem; }
td .key{ display:block; font-family:var(--font-mono); font-size:0.6875rem;
  color:var(--ink-muted); overflow-wrap:anywhere; }
.sources{ list-style:none; padding:0; margin:var(--space-3) 0 0; font-size:0.8125rem;
  color:var(--ink-body); }
.sources li{ padding:2px 0; }
.sources span{ font-weight:600; color:var(--ink); margin-right:6px; }
.meta.data{ margin-top:var(--space-1); }
footer{ margin-top:var(--space-7); padding-top:var(--space-3); border-top:1px solid var(--rule);
  display:flex; justify-content:space-between; gap:var(--space-3); color:var(--ink-muted);
  font-size:0.875rem; }
@media (max-width:720px){ .cards{ grid-template-columns:1fr; } h1{ font-size:2.25rem; } }
@media print{
  @page{ size:A4; margin:0; }  /* linen to the paper's edge; the page padding is main's */
  html{ font-size:8.5pt; background:var(--linen); }
  body{ -webkit-print-color-adjust:exact; print-color-adjust:exact; }
  main{ max-width:none; padding:12mm 13mm; }
  p{ max-width:none; margin-bottom:6px; }
  .logo{ width:130px; margin-bottom:10px; }
  header{ margin-bottom:10px; }
  h1{ font-size:2.4rem; } h2{ font-size:1.5rem; margin-bottom:6px; }
  .label{ margin-bottom:4px; }
  .meta{ margin-top:6px; }
  .lineage{ display:none !important; }
  .fig{ border-bottom:0; }
  .ref{ display:inline; font-size:0.65em; vertical-align:super; color:var(--ink-muted); }
  .stat{ font-size:3rem; }
  .need{ font-size:1.6rem; margin-bottom:12px; max-width:none; }
  .stat::after{ margin-top:6px; }
  .headline{ font-size:1rem; }
  .cards{ margin:12px 0; gap:12px; }
  .card{ min-height:0; padding:14px 18px; border-radius:40px 6px 40px 6px; }
  .card h3{ font-size:1.1rem; margin-bottom:4px; }
  .card .value{ font-size:2rem; }
  section{ break-inside:avoid; padding:8px 0; }
  blockquote{ padding:10px 14px; margin-bottom:8px; font-size:0.95rem; }
  .rows li{ padding:4px 0; }
  .numeral{ font-size:1.1rem; }
  footer{ margin-top:12px; }
  #outlook, .figures{ break-before:page; padding-top:12mm; }
  #outlook{ border-top:0; }
  table{ font-size:0.72rem; }
  th, td{ padding:3px 6px 3px 0; }
}
"""


def _e(text: object) -> str:
    return html.escape(str(text), quote=True)


def _row(term: str, value: str) -> str:
    # spans only: a block element inside a paragraph would close the paragraph
    return f'<span class="row"><span class="term">{_e(term)}</span><span>{value}</span></span>'


def publisher_label(passage: dict[str, Any]) -> str:
    """Who wrote a passage: FEWS NET (also when unrecorded, as in older indexes), else the
    agency, with where Maguta found it ("IFRC, via ReliefWeb")."""
    publisher = str(passage.get("publisher") or "FEWS NET")
    return publisher if publisher == "FEWS NET" else f"{publisher}, via ReliefWeb"


def lineage(figure: dict[str, Any]) -> str:
    """The lineage card of one figure, as definition rows."""
    rows = []
    if "passage_id" in figure:
        rows.append(_row("Report", _e(figure.get("report", ""))))
        rows.append(_row("Month", _e(str(figure.get("month", ""))[:7])))
        rows.append(_row("Section", _e(figure.get("section", ""))))
        source = _e(publisher_label(figure))
        rows.append(_row("Source", f'<a href="{_e(figure.get("url", ""))}">{source}</a>'))
    elif "rule" in figure:
        rows.append(_row("Value", f"{_e(_number(figure['value']))} {_e(figure['unit'])}"))
        rows.append(_row("Rule", _e(figure["rule"])))
        rows.append(
            _row("From", f"{len(figure['derived_from'])} figures, each with its own lineage")
        )
    else:
        rows.append(
            _row("Value", f"{_e(_number(figure.get('value')))} {_e(figure.get('unit', ''))}")
        )
        rows.append(_row("What", _e(indicator_label(str(figure.get("indicator", ""))))))
        rows.append(_row("Indicator", f'<span class="chip">{_e(figure.get("indicator"))}</span>'))
        period = f"{figure.get('period_start')} to {figure.get('period_end')}"
        rows.append(_row("Period", _e(period)))
        where = figure.get("place") or ""
        if figure.get("market"):
            where = f"{figure['market']}, {where}" if where else figure["market"]
        rows.append(_row("Place", _e(f"{where} ({figure.get('pcode', '')})")))
        rows.append(_row("Method", f'<span class="chip">{_e(figure.get("method"))}</span>'))
        sources = "; ".join(
            f"{source_label(str(s.get('source_id')))}, retrieved {s.get('retrieved_at')}"
            for s in figure.get("sources") or ()
        )
        if sources:
            rows.append(_row("Sources", _e(sources)))
        if figure.get("bundles"):
            rows.append(_row("Bundle", f'<span class="chip">{_e(figure["bundles"][0])}</span>'))
    return '<span class="rows-l">' + "".join(rows) + "</span>"


class _Renderer:
    def __init__(self, brief: Brief) -> None:
        self.brief = brief
        self.refs: dict[str, int] = {}

    def ref(self, fid: str) -> int:
        return self.refs.setdefault(fid, len(self.refs) + 1)

    def fig(self, f: Fig) -> str:
        n = self.ref(f.id)
        card = (
            f'<span class="lineage" role="tooltip"><span class="id">{_e(f.id)}</span>'
            f"{lineage(self.brief.figures[f.id])}</span>"
        )
        return (
            f'<span class="fig" tabindex="0" data-id="{_e(f.id)}">{_e(f.text)}{card}</span>'
            f'<sup class="ref">{n}</sup>'
        )

    def segments(self, segments: Sequence[Segment]) -> str:
        return "".join(_e(s) if isinstance(s, str) else self.fig(s) for s in segments)

    def page(self) -> str:
        b = self.brief
        logo = logo_svg()
        cards = "".join(
            f'<div class="card card--{CARD_COLOURS[i % 3]}"><h3>{_e(c.title)}</h3>'
            f'<p class="value">{self.fig(c.fig)}</p><p>{_e(c.caption)}</p></div>'
            for i, c in enumerate(b.cards)
        )
        sections = []
        for s in b.sections:
            body = "".join(f"<p>{self.segments(p)}</p>" for p in s.paragraphs)
            for q in s.quotes:
                body += (
                    f"<blockquote><p>“{_e(q['text'])}”</p>"
                    f'<p class="attribution">{self.fig(Fig(q["passage_id"], "FEWS NET"))}, '
                    f"{_e(q['report'])}, "
                    f"{_e(_month(q['month']))}, section “{_e(q['section'])}”. "
                    f'<a href="{_e(q["url"])}">Read the report</a>.</p></blockquote>'
                )
            sections.append(
                f'<section id="{_e(s.key)}"><p class="label">{_e(s.label)}</p>'
                f"<h2>{_e(s.title)}</h2>{body}</section>"
            )
        if b.gaps:
            rows = "".join(
                f'<li><span class="numeral">{i:02d}</span><span>{_e(g)}</span></li>'
                for i, g in enumerate(b.gaps, 1)
            )
            sections.append(
                '<section id="gaps"><p class="label">Data gaps</p>'
                "<h2>What this brief cannot see</h2>"
                f'<ol class="rows">{rows}</ol></section>'
            )
        stat = self.fig(b.stat)
        need = f'<p class="need">{self.segments(b.need)}</p>' if b.need else ""
        headline = self.segments(b.headline)
        figures = self.figure_table()
        return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_e(b.country)} food security brief, {_e(b.month)} · Maguta</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="stylesheet" href="{FONTS}">
<style>{CSS}</style>
</head>
<body>
<main>
<header>
{logo}
<p class="label">Food security brief</p>
<h1>{_e(b.country)}, <em>{_e(b.month)}</em></h1>
<p class="meta">Data: {_e(", ".join(b.data))}. Composed on {b.as_of.day} {b.as_of:%B %Y}.</p>
<p class="meta data">Every number links to the data it came from:
hover or focus it. Composed by Maguta {_e(version("maguta"))} from public data; no figure is
written by a language model.</p>
</header>
{need}<p class="stat">{stat}</p>
<p class="headline">{headline}</p>
<div class="cards">{cards}</div>
{"".join(sections)}
<section class="figures" id="figures"><p class="label">Lineage</p>
<h2>Where every figure comes from</h2>{figures}</section>
<footer><span>Maguta · Comfort Zhou · University of Trento</span>
<span>Data: FEWS NET, CHIRPS and WFP via HDX, OCHA COD. Maguta is not endorsed by FEWS NET.</span>
</footer>
</main>
</body>
</html>
"""

    def figure_table(self) -> str:
        """Every figure the brief shows, in plain words with its key beneath, and its
        sources as letters into one list below the table (not repeated on every row)."""
        letters: dict[str, str] = {}

        def letter(source: str) -> str:
            return letters.setdefault(source, _letter(len(letters)))

        rows = []
        for fid, n in sorted(self.refs.items(), key=lambda kv: kv[1]):
            f = self.brief.figures[fid]
            if "passage_id" in f:
                what = f"Report passage, {_e(f.get('section', ''))}"
                value, when = "quoted", str(f.get("month", ""))[:7]
                source = letter(f"{publisher_label(f)}, {f.get('report', 'report')}")
            elif "rule" in f:
                what, value = _e(f["rule"]), f"{_number(f['value'])} {f['unit']}"
                when, source = "", f"from {len(f['derived_from'])} figures"
            else:
                key = str(f.get("indicator", ""))
                what = f'{_e(indicator_label(key))}<span class="key">{_e(key)}</span>'
                value = f"{_number(f.get('value'))} {f.get('unit', '')}"
                when = f"{f.get('period_start')} to {f.get('period_end')}"
                ids = sorted(dict.fromkeys(str(s.get("source_id")) for s in f.get("sources") or ()))
                source = " ".join(sorted(letter(source_label(i)) for i in ids))
            rows.append(
                f'<tr><td>{n}</td><td>{what}<span class="key">{_e(fid)}</span></td>'
                f"<td>{_e(value)}</td><td>{_e(when)}</td><td>{_e(source)}</td></tr>"
            )
        listed = "".join(f"<li><span>{_e(x)}</span> {_e(name)}</li>" for name, x in letters.items())
        return (
            "<table><thead><tr><th>Ref</th><th>What</th><th>Value</th><th>Period</th>"
            f"<th>Source</th></tr></thead><tbody>{''.join(rows)}</tbody></table>"
            f'<ul class="sources">{listed}</ul>'
        )


def _number(value: Any) -> str:
    """A stored value as a reader writes it: 7311512.0 as 7,311,512; 0.5344 as it is."""
    if isinstance(value, int | float) and not isinstance(value, bool) and float(value).is_integer():
        return f"{int(value):,}"
    return str(value)


def _letter(i: int) -> str:
    """0 as A, 25 as Z, 26 as AA: a short key into the list of sources."""
    out = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        out = chr(65 + r) + out
    return out


def logo_svg() -> str:
    """The logo inline: the colour version on linen, the on dark version in dark mode."""
    light = (BRAND / "maguta-logo-color.svg").read_text(encoding="utf-8")
    dark = (BRAND / "maguta-logo-on-dark.svg").read_text(encoding="utf-8")
    return light.replace(
        "<svg ", '<svg class="logo logo--light" role="img" aria-label="maguta" ', 1
    ) + dark.replace("<svg ", '<svg class="logo logo--dark" role="img" aria-label="maguta" ', 1)


def _month(iso: str) -> str:
    return f"{date.fromisoformat(str(iso)[:10]):%B %Y}"


def render(brief: Brief) -> str:
    return _Renderer(brief).page()
