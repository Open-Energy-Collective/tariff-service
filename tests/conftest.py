"""Runs before any test module imports the app, whichever folder's tests come first."""

import os
import tempfile

_v1_db = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
_v1_db.close()
os.environ["V1_DATABASE_URL"] = f"sqlite:///{_v1_db.name}"
