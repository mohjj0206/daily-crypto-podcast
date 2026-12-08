# Historical backup archive

This branch preserves the complete `backups/` directory as it existed on main before the 2026-12-08 cleanup.

- Snapshot source: `main` commit `42ef8c555e05bfcae4313ee3fc9ff40149c9d8a8`
- Purpose: manual rollback and historical comparison only.
- These files are not runtime dependencies and must never be imported, globbed, parsed, indexed, or loaded by production workflows.
- Do not merge this archive branch into `main`. Switch to it only for an explicitly requested restoration or historical review.
