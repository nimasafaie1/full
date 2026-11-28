# Chap Alma bot audit — 2026-11-28

## Scope and safety

- Audited the source files in this repository.
- All changes are isolated to `audit/chapalma-hardening-2026-11-28`; `main` was not modified.
- No bot token, `.env`, SQLite database, persistence file, Telegram API session, or VPS was used.
- No live polling or customer/admin message was sent.

## Confirmed defects corrected

1. **Database path configuration was ignored.** `config.py` populated `CHAPALMA_DB_NAME`, but `database.py` always selected a local `orders.db`. The database module now honors the configured path, and configuration defaults use `setdefault` so an explicit environment override is preserved.
2. **Persistence path configuration was ignored.** The application always used the relative `bot_persistence.pkl` despite a configured persistence path. It now uses `PERSISTENCE_FILE`.
3. **Conversation recovery did not consistently target the configured persistence file.** Startup recovery now uses the configured path and retains the PTB 22.8 default single-file persistence format. A regression test verifies that orphaned states are removed while valid states and user data are preserved; a backup is created before replacement.
4. **The registration conversation had no `/start` fallback.** It now handles `/start` while registration is active.
5. **`/cancel` had no response outside an active conversation.** A global handler was added after conversation handlers so active conversations still get their own fallback first.
6. **Unmatched private text could be silently ignored.** A final private-text fallback now returns a short recovery instruction without consuming commands or messages already handled by a conversation.
7. **Update delivery was not explicitly constrained.** Polling now requests all PTB update types, and a metadata-only log entry records receipt of updates without storing message text or personal data.
8. **Importing `bot.py` created database tables.** Database creation now occurs in `main()`, not at import time.
9. **Two existing tests used the wrong source path** because they assumed tests lived one directory below the project root. Both paths were corrected.

## Verification

The GitHub Actions workflow performs:
- dependency installation from `requirements.txt`
- `compileall` over the repository
- import of the bot module using a dummy offline token (no polling or Telegram API calls)
- full unittest discovery, including the new persistence sanitizer regression test

A green run verifies compilation, import/registration, and the offline test suite. It does **not** prove live Telegram delivery, network stability, correct token deployment, or single-instance operation.

## Remaining live-only diagnosis

The original report of button messages receiving no response cannot be attributed conclusively to a handler defect from source inspection alone. If the new `TELEGRAM_UPDATE_RECEIVED` log appears when a button is pressed, Telegram delivered the update and investigation should continue through conversation state and handler execution. If it does not appear, the problem is upstream of the handlers (polling process, network, webhook/long-polling configuration, or another process using the same bot identity). This branch has not been deployed or connected to Telegram.
