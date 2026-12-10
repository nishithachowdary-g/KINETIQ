import os
import sys
from pathlib import Path

# Ensure backend/ is on sys.path
BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

# Use isolated test SQLite DB
os.environ["DATABASE_URL"] = "sqlite:///./test_kinetiq.db"
os.environ["JWT_SECRET_KEY"] = "test-secret-key-for-pytest-suite-only-32chars"
