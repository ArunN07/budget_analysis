---
name: pdf-export-pipeline
description: "Generate unified edge-to-edge Dark Obsidian widescreen vector PDFs across all 12 tabs using headless Chrome/Edge with isolated user-data-dir."
---

# PDF Export Pipeline Skill

## Server Implementation (`app/server.py` -> `GET /api/export-pdf`)
- Discover Chrome, Edge, Brave, or Chromium across macOS (`/Applications/*.app/...`), Windows (`C:\Program Files\...`), and Linux (`which`).
- Run `asyncio.create_subprocess_exec` (never blocking the uvicorn loop so Chrome can fetch `/api/*` concurrently from the same server).
- Always pass:
  - `--headless=new --disable-gpu --no-sandbox --disable-extensions`
  - `--user-data-dir=<temp_profile>` (prevents conflict with the user's open Chrome window on Windows)
  - `--window-size=1540,1000 --virtual-time-budget=9000 --no-pdf-header-footer`
- Use `tempfile.TemporaryDirectory(ignore_cleanup_errors=True)` to prevent Windows file-handle release `PermissionError`s.

## Print CSS (`app/static/styles.css`)
- Use `@page { size: 16in 10.5in; margin: 0; }` + body padding (`22px 26px`) on `#090e1a` for zero white borders and 100% theme consistency.
- Hide `.topbar`, `.sidebar`, `.settings-menu`, `.slider-bar`, `.viz-pills`, `.drawer`, `.d3-tooltip`.
- Expand `.table-wrap` (`max-height: none; overflow: visible`) with `thead { display: table-header-group; }` and `tr { break-inside: avoid; }`.
