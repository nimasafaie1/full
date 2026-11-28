Chap Alma - Analytics update (offline test copy only)

Files:
- database.py: persists analytics metadata with order_items, adds safe recovery,
  product-level sales breakdown and session-based conversion metrics.
- handlers.py: invokes recovery when /analytics is requested and displays the new sections.
- tests/test_analytics_reporting.py: regression tests for mixed carts, discount allocation,
  confirmed revenue, recovery/idempotency, and session conversion.

Apply only to:
C:\Users\nima\Desktop\chapalma_work

Replace the matching files in that offline test folder. Do not copy to the production bot,
VPS, or production database. No .env, orders.db, or Telegram credentials are included.

Validation performed in an isolated temporary SQLite database:
- 12 selected existing + new tests passed.
- Python compile validation passed.
- The complete uploaded test suite could not be run because test_exports.py imports
  export_excel.py, which was not included in the supplied ZIP. This is a missing test
  dependency in the archive, not a test assertion failure.
