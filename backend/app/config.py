import os
from pathlib import Path

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./surgitwin.db")  # prod: postgresql+psycopg://user:pw@host/surgitwin
STORAGE_ROOT = Path(os.getenv("STORAGE_ROOT", "./data/studies")).resolve()
MAX_UPLOAD_MB = int(os.getenv("MAX_UPLOAD_MB", "4096"))          # compressed upload cap
MAX_UNZIPPED_MB = int(os.getenv("MAX_UNZIPPED_MB", "8192"))       # zip-bomb guard
# "key1:admin,key2:doctor,key3:service". Unset => DEV MODE (auth off, everyone is admin).
API_KEYS = {k: r for k, r in (p.split(":", 1) for p in os.getenv("API_KEYS", "").split(",") if ":" in p)}
REQUIRE_AUTH = os.getenv("REQUIRE_AUTH", "0") == "1"
ADMIN_USERNAME, ADMIN_PASSWORD = os.getenv("ADMIN_USERNAME"), os.getenv("ADMIN_PASSWORD")  # bootstrap first admin
DEV_MODE = not API_KEYS and not REQUIRE_AUTH

# 1 = create tables on startup (dev/SQLite). Set 0 when you manage the schema with Alembic (PostgreSQL).
AUTO_CREATE_TABLES = os.getenv("AUTO_CREATE_TABLES", "1") == "1"
