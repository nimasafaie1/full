# Chap Alma — patch for the isolated test bot

## Replace only these four files in the separate test-bot folder

- bot.py
- database.py
- handlers.py
- states.py

These are the four files changed from the six source files uploaded for this task.

## Keep the existing files in your test project

Do NOT replace: config.py, .env, orders.db, prices.py, file_utils.py, export_excel.py, keyboards.py, jobs.py, or any token/configuration/persistence files.

Important: prices.py and file_utils.py in the earlier full working archive were reconstructed for local compatibility and were not verified as exact copies of your repository versions. In particular, do not use the reconstructed prices.py for real order pricing. Keep your own original project copies.

## Before running

- Confirm config.py points only to the test bot token and test admin group.
- Keep the test bot's own database separate from any main/production database.
- Install dependencies from your project's existing requirements.txt if needed.
- Run only from the separate test-bot directory.

The code was not started against Telegram. Offline tests and syntax compilation passed; manual Telegram interaction tests remain necessary.
