"""Print the HTML brief to PDF with a headless Chromium browser (Edge or Chrome).

No browser is bundled: the one on the machine is used, found from ``MAGUTA_BROWSER``, the
PATH, or the usual install locations on Windows, macOS and Linux. The page's print styles
lay it out on A4 with the figure table as the lineage.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from collections.abc import Sequence
from pathlib import Path

CANDIDATES: Sequence[str] = (
    "msedge",
    "microsoft-edge",
    "google-chrome",
    "chrome",
    "chromium",
    "chromium-browser",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
)
TIMEOUT_S = 120


class BrowserNotFoundError(RuntimeError):
    """No Chromium based browser to print with."""


def find_browser() -> str:
    if explicit := os.environ.get("MAGUTA_BROWSER"):
        return explicit
    for name in CANDIDATES:
        found = shutil.which(name) or (name if Path(name).is_file() else None)
        if found:
            return found
    msg = "no Edge or Chrome found to print the PDF; set MAGUTA_BROWSER to its path"
    raise BrowserNotFoundError(msg)


def print_pdf(page: Path, out: Path, browser: str | None = None) -> Path:
    exe = browser or find_browser()
    command = [
        exe,
        "--headless=new",
        "--disable-gpu",
        "--no-first-run",
        "--no-pdf-header-footer",
        f"--print-to-pdf={out.resolve()}",
        page.resolve().as_uri(),
    ]
    subprocess.run(command, check=True, capture_output=True, timeout=TIMEOUT_S)
    if not out.exists() or out.stat().st_size == 0:
        msg = f"{exe} did not write {out}"
        raise RuntimeError(msg)
    return out
