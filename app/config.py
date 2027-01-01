"""Application configuration loaded from environment variables."""

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
VERSION = (BASE_DIR / "VERSION").read_text(encoding="utf-8").strip()

# Databases, built by seed/build_db.py
V1_DB_PATH = DATA_DIR / "v1.db"
V1_DATABASE_URL = os.getenv("V1_DATABASE_URL", f"sqlite:///{V1_DB_PATH}")
V2_DB_PATH = DATA_DIR / "v2.db"

# Auth
JWT_SECRET = os.getenv("JWT_SECRET", "dev-secret-change-me")
JWT_ALGORITHM = "HS256"

# Rate limiting
RATE_LIMIT_PER_MINUTE = int(os.getenv("RATE_LIMIT_PER_MINUTE", "20"))

# Environment
ENV = os.getenv("ENV", "development")
