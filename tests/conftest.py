"""Rend le paquet `agents` importable depuis les tests (la racine du dépôt n'est pas dans sys.path)."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
