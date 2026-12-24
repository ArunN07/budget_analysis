---
description: "Connect a new bank, app, or file format without touching the engine, the models, or the pages."
---

# Add a New Data Source or File Format

1. **Decide what is new.** A file with other columns needs no code: use the Settings page, under Data. A new file type needs a reader. A live connection needs a source.
2. **File type (Sub-Agent: `backend-architect`):** add a class with `can_read(data)` and `read(data)` to `READERS` in `app/ingest/readers.py`. Return rows of text; the header row is found for you. Raise `ValueError` with a sentence the user can act on.
3. **Live connection (Sub-Agent: `backend-architect`):**
   - Write a `LedgerSource` in `app/sources/<name>.py` with `id`, `label`, `kind`, `files`, `profile_path`, and `sync(full, progress)`.
   - Write the ledger in the final columns with `write_ledger()`. Download to a staging place, check it, and replace the old file last.
   - Read passwords from the environment. Never store or log them.
   - Add it to `FixedSources(...)` in `default_registry()`. The card, the sync button, and the progress text need no change.
4. **Tests:** synthetic files in `tests/test_ingest.py` or `tests/test_sources.py`, and a fake server for a connection. Never call the real service.
5. **Verify (Sub-Agent: `qa-verifier`):** load a sample, switch between sources, check that the other profile did not change, and run the tests on Python 3.11.
