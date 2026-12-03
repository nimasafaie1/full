import os
from pathlib import Path

env_file = Path(__file__).with_name(".env")
if env_file.exists():
    for line in env_file.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))

_project_dir = Path(__file__).resolve().parent
os.environ.setdefault("CHAPALMA_DB_NAME", str(_project_dir / "test_orders.db"))
os.environ.setdefault("CHAPALMA_PERSISTENCE_FILE", str(_project_dir / "test_bot_persistence.pkl"))

BOT_TOKEN = os.getenv("BOT_TOKEN", "")
GROUP_ID = int(os.getenv("GROUP_ID", "0"))
EXAM_CHANNEL_ID = int(os.getenv("EXAM_CHANNEL_ID", "0"))
SPECIAL_COLLECTION_ARCHIVE_CHANNEL_ID = int(os.getenv("SPECIAL_COLLECTION_ARCHIVE_CHANNEL_ID", "0"))
DROP_PENDING_UPDATES = True
PERSISTENCE_FILE = os.getenv("CHAPALMA_PERSISTENCE_FILE", str(_project_dir / "test_bot_persistence.pkl"))

def _parse_id_set(env_name: str, default_value: str) -> set[int]:
    raw = os.getenv(env_name, default_value)
    try:
        return {int(value.strip()) for value in raw.split(",") if value.strip()}
    except ValueError as exc:
        raise RuntimeError(f"{env_name} must contain comma-separated Telegram numeric IDs") from exc


# IDs are configurable through the protected .env/environment, not scattered
# through handler code. Defaults preserve the repository's current test admin.
ADMIN_IDS = _parse_id_set("ADMIN_IDS", "65653596")
OWNER_IDS = _parse_id_set("OWNER_IDS", "65653596")

def is_admin_user(user_id):
    return user_id in ADMIN_IDS or user_id in OWNER_IDS

def is_owner_user(user_id):
    return user_id in OWNER_IDS

CARD_NUMBER = os.getenv("CARD_NUMBER", "")
CARD_HOLDER = os.getenv("CARD_HOLDER", "")
BACKUP_ENCRYPTION_KEY = os.getenv("BACKUP_ENCRYPTION_KEY", "")
