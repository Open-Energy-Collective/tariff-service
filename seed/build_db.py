"""Build the databases from the seed files.

Usage: python seed/build_db.py [--check [--github]]
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from seed.v1 import build_db as v1

if __name__ == "__main__":
    sys.exit(v1.main())
