"""Finds the data pack and imports the company's backend from it.

Every other module gets the backend from here, so the path is in one place.
"""
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"                  # the unzipped data pack (not committed)
DOCS_DIR = DATA_DIR / "docs"                  # policies and runbooks

if not (DATA_DIR / "backend.py").exists():
    raise RuntimeError(f"No backend.py in {DATA_DIR}. Unzip veldra_ops_pack.zip and name the folder 'data'.")

sys.path.insert(0, str(DATA_DIR))
import backend  # noqa: E402,F401
