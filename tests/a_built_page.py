"""A folder holding what a build of the page leaves: its entry and the files it asks for."""
from __future__ import annotations

from pathlib import Path

BUILT_PAGE = {
    "index.html": "<!doctype html><title>Virtual UAV camera</title><div id=\"root\"></div>",
    "assets/page-1a2b3c.js": "fetch('/api/worlds')",
    "assets/page-1a2b3c.css": "body { margin: 0 }",
}
BESIDE_THE_PAGE = "kept-off-the-page.txt"


def a_built_page(folder: Path) -> Path:
    for name, text in BUILT_PAGE.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(text, encoding="utf-8")
    (folder.parent / BESIDE_THE_PAGE).write_text("not the page's", encoding="utf-8")
    return folder
