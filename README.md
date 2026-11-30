# Chap Alma Bot

Telegram ordering bot for Chap Alma print services.

## Runtime configuration

1. Copy `.env.example` to `.env`.
2. Fill in the real values on the target machine. Never commit `.env`.
3. Keep the SQLite database and PicklePersistence file outside the repository.

Required settings:

- `BOT_TOKEN`: Telegram bot token.
- `GROUP_ID`: private management group ID.
- `ADMIN_IDS` and `OWNER_IDS`: comma-separated Telegram numeric user IDs.
- `CARD_NUMBER` and `CARD_HOLDER`: payment details.
- `CHAPALMA_DB_NAME`: database path.
- `CHAPALMA_PERSISTENCE_FILE`: persistent Telegram conversation/user-data path.
- `EXAM_CHANNEL_ID`: optional exam channel ID. Set this only when the bot is an administrator in that channel and can edit channel messages.

## Requested feature operations

### Emami grade-12 chemistry collection

An administrator sends this command in the management group:

```text
/emami_chemistry_upload
```

Then sends the PDF file. The bot checks the PDF, records its page count, and replaces the currently published collection. The customer-facing button is shown only in Emami / grade 12 and remains a separate collection, not a chapter submenu.

### Exam-channel print button

For channel posts to receive a print button:

- Set `EXAM_CHANNEL_ID` in the protected environment.
- Make the bot a channel administrator with permission to edit messages.
- Register the corresponding exam through the bot's exam-registration flow so its Telegram document ID can be matched to the catalog.
- The customer must start the bot before a private order can be created. A channel button supplies a deep link for users who have not started it yet.

### A6 order documents

When a receipt creates an order, the bot sends an A6 packing slip to the management group. Shipped orders also receive a separate A6 recipient label. Pickup orders do not receive a shipping label.

On Ubuntu, install a Persian-capable font before running the bot:

```bash
sudo apt-get install -y fonts-dejavu-core
```

If the font is installed elsewhere, set `CHAPALMA_PDF_FONT` to the regular TTF font path.

## Tests

Install dependencies and run:

```bash
python -m pip install -r requirements.txt
python -m compileall -q .
python -m unittest discover -s tests -v
```

The feature-check workflow runs the same compile and regression checks on GitHub Actions.

## Safety boundary

This feature branch is isolated from production. Do not deploy it or point it at a production database until the regression suite and the separate read-only server/security audit are complete.
