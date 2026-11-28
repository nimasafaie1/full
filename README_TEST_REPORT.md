# Chap Alma — isolated working copy

This folder is an isolated working copy based on the stable source files uploaded in the conversation, supplemented with `prices.py`, `file_utils.py`, and `export_excel.py` from the public repository `nimasafaie1/12`.

## Changes included

1. **Arman exams**
   - The Arman path now explicitly clears/ignores a stale `subject` left by a previously selected provider.
   - The query remains provider + selected grade only; it does not change the stored exam records.

2. **Receipt review and resubmission**
   - Each receipt gets admin inline actions: approve or reject.
   - Rejection reasons are the four short labels agreed previously, shown in a 2×2 layout: `فیش ناخوانا`, `فیش نامعتبر`, `مبلغ کمتر`, `مبلغ بیشتر`.
   - A rejected receipt is preserved as a payment attempt. The customer receives a `ارسال مجدد فیش` button.
   - A replacement receipt creates a new payment attempt attached to the same order ID. It does not create a new order.
   - The replacement flow is a separate ConversationHandler, so the main order flow is not left waiting for another receipt.

3. **Payment vs. fulfillment**
   - Payment confirmation changes only the payment/order payment status and sends only a payment-confirmation message.
   - Fulfillment remains a separate admin action by replying to the receipt message:
     - `آماده تحویل` — only for in-person pickup.
     - `تحویل حضوری انجام شد` — only after the pickup order is marked ready.
     - `ارسال شد` — only for supported shipping methods.
   - The database methods enforce the stage ordering and delivery-method restrictions.

4. **Preserved order cart**
   - The existing multi-booklet cart behavior remains intact; multiple booklet items stay under one order.

5. **Export helpers**
   - The export module uses the project's `connect()` function consistently instead of opening a hard-coded `orders.db` path.
   - The malformed foreign-concourse label was corrected to `خارجی`.

6. **Database migration**
   - `create_tables()` adds the new payment-attempt and fulfillment columns if they are missing.
   - No user database is included in this package; migration tests use temporary SQLite databases only.

## Offline verification

Command:

```bash
python -m unittest discover -s tests -v
python -m compileall -q .
```

Result: **11 unit tests passed** and Python compilation passed.

The tests cover the Arman stale-subject regression, Arman grade filtering, payment rejection and resubmission history, payment/fulfillment separation, pickup and shipping stage restrictions, multi-booklet order preservation, legacy payment-table migration, rejection labels, and Excel exports.

## Not performed

- The bot was not started.
- No Telegram API calls or live bot interactions were made.
- No production bot, VPS, production database, or GitHub repository was modified.
- Live Telegram behavior still needs a manual test in the isolated test bot.

## Intentionally excluded

`config.py`, `.env`, bot tokens, persistence files, and SQLite databases are not included. Keep your own local configuration separate. Do not paste bot tokens into chat.
