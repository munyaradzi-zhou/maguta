"""The question page: one self contained HTML document in the Olive Grove design system.

It reuses the brief's tokens and lineage cards, adds the question form, a status pill per
outcome (verified with a leaf dot, repaired on wheat, refused on stone) and a download of
the answer's provenance bundle. No framework: a small script posts to ``/api/ask``.
"""

from __future__ import annotations

import html
from importlib.metadata import version
from typing import Any

from maguta.briefs.html import CSS, FONTS, logo_svg

EXAMPLES = (
    "Which markets have a maize grain price alert, and at what level?",
    "Which districts are in IPC Phase 3 or worse in the current situation?",
    "What is the national maize grain price forecast for the next three months?",
    "Which districts have had less than 75% of normal rainfall so far this season?",
    "Which districts in Malawi are in IPC Phase 3 or worse in the current situation?",
)

PAGE_CSS = """
.lede{ font-size:1.125rem; margin-top:var(--space-3); }
form{ margin:var(--space-5) 0 var(--space-3); }
textarea{ width:100%; min-height:96px; resize:vertical; padding:var(--space-2);
  font:400 1rem/1.5 var(--font-sans); color:var(--ink); background:var(--surface);
  border:1px solid var(--rule); border-radius:var(--radius-md); }
textarea:focus, button:focus-visible, .example:focus-visible{ outline:2px solid var(--olive);
  outline-offset:2px; }
.controls{ display:flex; flex-wrap:wrap; align-items:center; gap:var(--space-3);
  margin-top:var(--space-2); }
button{ font:600 1rem/1 var(--font-sans); border:0; cursor:pointer; border-radius:999px;
  padding:14px var(--space-3); background:var(--olive); color:#F1EFE2; }
button[disabled]{ opacity:0.6; cursor:progress; }
.check{ color:var(--ink-body); font-size:0.9375rem; display:flex; gap:8px; align-items:center; }
.check input{ accent-color:var(--olive); width:18px; height:18px; }
.examples{ display:flex; flex-wrap:wrap; gap:var(--space-1); margin:0 0 var(--space-5);
  padding:0; list-style:none; }
.example{ font:400 0.875rem/1.3 var(--font-sans); color:var(--ink-body); background:var(--panel);
  border:0; border-radius:999px; padding:8px 14px; text-align:left; }
#result{ display:none; background:var(--surface); border-radius:var(--leaf-corner);
  padding:var(--space-5); margin-bottom:var(--space-5); }
#result.shown{ display:block; }
.pill{ display:inline-flex; align-items:center; gap:8px; border-radius:999px; padding:6px 14px;
  font:600 0.875rem/1 var(--font-sans); margin-bottom:var(--space-3); }
.pill--pass{ background:var(--olive); color:#F1EFE2; }
.pill--pass::before{ content:""; width:8px; height:8px; border-radius:50%; background:#4F8424; }
.pill--repair{ background:var(--wheat); color:#1E2010; }
.pill--refuse, .pill--uncited{ background:var(--stone); color:#1E2010; }
#status{ color:var(--ink-body); font-size:0.9375rem; display:none; }
#status.shown{ display:block; }
#answer p, #answer li{ color:var(--ink); }
#answer ul{ margin:0 0 var(--space-2); padding-left:1.25rem; }
#answer li{ margin-bottom:var(--space-1); }
.fig.chip{ white-space:nowrap; border-bottom:0; color:var(--olive-deep); }
.notes{ margin:var(--space-3) 0 0; padding:0; list-style:none; }
.notes li{ color:var(--ink-body); font-size:0.875rem; padding:6px 0;
  border-top:1px solid var(--rule); }
.answer-meta{ display:flex; flex-wrap:wrap; gap:var(--space-3); color:var(--ink-muted);
  font-size:0.875rem; margin-top:var(--space-3); }
.answer-meta button{ background:none; color:var(--olive); padding:0; font-weight:400;
  text-decoration:underline; border-radius:0; }
#error{ color:var(--ink); background:var(--wheat); border-radius:var(--radius-md);
  padding:var(--space-2) var(--space-3); display:none; }
#error.shown{ display:block; }
.how{ display:grid; grid-template-columns:repeat(3, minmax(0, 1fr)); gap:var(--space-5); }
.how h3{ font-size:1.25rem; margin-bottom:var(--space-1); }
@media (max-width:720px){ .how{ grid-template-columns:1fr; } }
@media (prefers-color-scheme: dark){
  .pill--pass{ background:var(--olive-deep); }
  .fig.chip{ color:var(--olive); }
}
"""

SCRIPT = """
const form = document.getElementById('ask');
const box = document.getElementById('question');
const go = document.getElementById('go');
const result = document.getElementById('result');
const error = document.getElementById('error');
const status = document.getElementById('status');
const LABELS = {pass: 'Verified', repair: 'Repaired: unverifiable sentences removed',
  refuse: 'Refused: no answer could be traced to the data',
  uncited: 'No figure cited: see what was looked up below'};
const WAKE_MS = 150000;  // the app scales to zero; three containers take about a minute
let bundle = null;
function esc(s){ const d = document.createElement('div'); d.textContent = s; return d.innerHTML; }
function pause(ms){ return new Promise(r => setTimeout(r, ms)); }
async function isReady(){
  try { return (await fetch('/readyz', {cache: 'no-store'})).ok; } catch (e) { return false; }
}
// Wake the app on arrival, so the first question does not wait for it, and say so if it
// is still asleep: a question sent to a waking app can lose its connection.
async function wake(){
  const shown = setTimeout(() => {
    status.textContent = 'Maguta sleeps when idle and is starting up; this takes about a minute.';
    status.classList.add('shown');
  }, 1500);
  const until = Date.now() + WAKE_MS;
  let ok = await isReady();
  while (!ok && Date.now() < until) { await pause(3000); ok = await isReady(); }
  clearTimeout(shown);
  status.classList.remove('shown');
  return ok;
}
const awake = wake();
async function post(question){
  const r = await fetch('/api/ask', {method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({question, plan: document.getElementById('plan').checked})});
  let data = null;
  try { data = await r.json(); } catch (e) { data = null; }
  return {r, data};
}
// One retry when the connection, not Maguta, failed: no reply, a gateway error, or a
// page that is not Maguta's JSON. A refusal or a rate limit is an answer, not retried.
async function ask(question){
  let reply = null;
  try { reply = await post(question); } catch (e) { reply = null; }
  const lost = reply === null || reply.data === null || [502, 504].includes(reply.r.status);
  if (!lost) return reply;
  go.textContent = 'Reconnecting…';
  await wake();
  go.textContent = 'Answering…';
  return post(question);
}
for (const b of document.querySelectorAll('.example')) {
  b.addEventListener('click', () => { box.value = b.textContent; box.focus(); });
}
form.addEventListener('submit', async (e) => {
  e.preventDefault();
  const question = box.value.trim();
  if (!question) return;
  go.disabled = true; go.textContent = 'Answering…';
  error.classList.remove('shown');
  try {
    await awake;
    const {r, data} = await ask(question);
    if (data === null) throw new Error('Maguta did not reply; please try again in a minute.');
    if (!r.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'request failed');
    bundle = data.bundle;
    const pill = document.getElementById('pill');
    const kind = data.outcome === 'pass' && !data.cited.length ? 'uncited' : data.outcome;
    pill.className = 'pill pill--' + kind;
    pill.textContent = LABELS[kind] || data.outcome;
    document.getElementById('answer').innerHTML = data.html;
    const notes = [];
    if ((data.looked_up || []).length) notes.push('Looked up: ' + data.looked_up.join('; '));
    for (const s of data.steps || []) notes.push('Step ' + s.id + ': ' + s.question);
    for (const c of data.caveats || []) notes.push('Caveat: ' + c);
    for (const s of data.removed || []) notes.push('Removed: ' + s);
    if (data.outcome !== 'pass') for (const p of data.problems || []) notes.push('Check: ' + p);
    document.getElementById('notes').innerHTML = notes.map(n => '<li>' + esc(n) + '</li>').join('');
    const meta = [data.cited.length + ' figures cited', data.tokens.toLocaleString() + ' tokens',
      esc(data.model)];
    meta.push('<button type="button" id="dl">Download provenance bundle</button>');
    document.getElementById('meta').innerHTML = meta.map(m => '<span>' + m + '</span>').join('');
    document.getElementById('dl').addEventListener('click', () => {
      const blob = new Blob([JSON.stringify(bundle, null, 1)], {type: 'application/json'});
      const a = document.createElement('a');
      a.href = URL.createObjectURL(blob); a.download = bundle.answer_id + '.json'; a.click();
    });
    result.classList.add('shown');
    result.scrollIntoView({behavior: 'smooth', block: 'start'});
  } catch (err) {
    error.textContent = err.message; error.classList.add('shown');
  } finally {
    go.disabled = false; go.textContent = 'Ask';
  }
  history.replaceState(null, '', '?q=' + encodeURIComponent(question));
});
const shared = new URLSearchParams(location.search).get('q');
if (shared) { box.value = shared; form.requestSubmit(); }
"""


def page(info: dict[str, Any], max_chars: int, has_brief: bool) -> str:
    e = html.escape
    examples = "".join(
        f'<li><button type="button" class="example">{e(q)}</button></li>' for q in EXAMPLES
    )
    brief = (
        '<p><a href="/brief">Read the Zimbabwe brief</a>, where every number opens its lineage '
        'too, or download it as <a href="/brief/brief.pdf">PDF</a>.</p>'
        if has_brief
        else ""
    )
    tracing = (
        "Questions and answers are traced with Langfuse to measure cost, speed and accuracy."
        if info.get("tracing")
        else ""
    )
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Maguta: ask about food security in Zimbabwe and Malawi</title>
<meta name="description"
  content="Answers on food security in Zimbabwe and Malawi where every number traces to its data.">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="stylesheet" href="{FONTS}">
<style>{CSS}{PAGE_CSS}</style>
</head>
<body>
<main>
<header>
{logo_svg()}
<p class="label">Food security intelligence for Zimbabwe and Malawi</p>
<h1>Ask, and see where <em>every number</em> comes from</h1>
<p class="lede">Maguta answers from FEWS NET, IPC, WFP prices, CHIRPS rainfall and other
agencies' reports on ReliefWeb. Each figure in an answer opens its lineage: the dataset,
period, place, method and provenance bundle. Answers that cannot be traced to the data
are repaired or refused.</p>
</header>
<form id="ask">
<label class="label" for="question">Your question</label>
<textarea id="question" name="question" maxlength="{max_chars}" required
  placeholder="e.g. Which markets have a maize grain price alert?"></textarea>
<div class="controls">
<button id="go" type="submit">Ask</button>
<label class="check"><input type="checkbox" id="plan"> Split into steps first (for questions
that combine several lookups)</label>
</div>
</form>
<ul class="examples" aria-label="Example questions">{examples}</ul>
<p id="status" role="status"></p>
<p id="error" role="alert"></p>
<section id="result" aria-live="polite">
<span id="pill" class="pill"></span>
<div id="answer"></div>
<ul id="notes" class="notes"></ul>
<div id="meta" class="answer-meta"></div>
</section>
<section>
<h2>How an answer is <em>checked</em></h2>
<div class="how">
<div><h3>Tools, not memory</h3><p>The model may only state figures returned by the Maguta
tools, each tagged with the id of the result it came from.</p></div>
<div><h3>A claim ledger</h3><p>Every number is checked against its cited figure: value,
place, period and unit. Quotes must match the report word for word.</p></div>
<div><h3>Repair or refuse</h3><p>Sentences that fail are removed; when nothing traceable
is left, Maguta says so instead of guessing.</p></div>
</div>
{brief}
</section>
<footer><span>Maguta {e(version("maguta"))} · {e(str(info.get("model", "")))}</span>
<span>A research prototype, not an official assessment. {e(tracing)}</span></footer>
</main>
<script>{SCRIPT}</script>
</body>
</html>"""
