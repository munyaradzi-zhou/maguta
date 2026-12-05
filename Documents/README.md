# Documents

Short documents for readers who will not read the code.

| Document | What it is |
|---|---|
| [Results framework](maguta-results-framework.pdf) (PDF, 3 pages) | How Maguta is managed for results: causal analysis, theory of change, indicators with baselines and targets, monitoring plan, inclusion and evaluation. |

Each PDF is printed from the HTML file of the same name, which holds the text and styles. After editing the HTML, print it again with Edge or Chrome:

```bash
uv run python -c "from pathlib import Path; from maguta.briefs.pdf import print_pdf; print_pdf(Path('Documents/maguta-results-framework.html'), Path('Documents/maguta-results-framework.pdf'))"
```
