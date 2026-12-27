import os
import tempfile
from pathlib import Path


TEST_DB = Path(tempfile.gettempdir()) / "alam_automations_test.sqlite3"
os.environ["DATABASE_PATH"] = str(TEST_DB)
