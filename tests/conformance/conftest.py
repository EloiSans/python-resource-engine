"""The suite's modules import each other by name (``world``, ``interfaces``)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
