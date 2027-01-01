"""Runs before any test module imports the app, whichever folder's tests come first."""

import atexit
import os
import tempfile
from pathlib import Path

_v1_db = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
_v1_db.close()
atexit.register(Path(_v1_db.name).unlink, missing_ok=True)
os.environ["V1_DATABASE_URL"] = f"sqlite:///{_v1_db.name}"
