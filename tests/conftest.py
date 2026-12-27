import os
import tempfile
from pathlib import Path


TEST_DIRECTORY = tempfile.TemporaryDirectory(prefix="alam-automations-pytest-")
TEST_DB = Path(TEST_DIRECTORY.name) / "alam_automations.sqlite3"
os.environ["DATABASE_PATH"] = str(TEST_DB)
