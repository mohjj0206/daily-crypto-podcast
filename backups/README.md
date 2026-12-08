# Historical archive index

The full historical backup set is preserved on the dedicated Git branch:

- `archive/historical-backups-2026-12-08`

That branch was created from the pre-cleanup main commit `42ef8c555e05bfcae4313ee3fc9ff40149c9d8a8` and retains the original `backups/` tree. The default `main` branch intentionally keeps only this index so routine checkout, code search, CI, and architecture reviews do not load archived source snapshots.

Do not merge the archive branch into `main`. Switch to it only for an explicitly requested historical comparison or restoration. Archived files are never runtime dependencies and are excluded from the production Docker build context.
