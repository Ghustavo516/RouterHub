from pathlib import Path
import os


DATA_DIR = Path(os.environ.get("ROTEADORHUB_DATA_DIR", "/data"))
DATABASE_FILE = DATA_DIR / "hub.sqlite3"
KEY_FILE = DATA_DIR / "master.key"
