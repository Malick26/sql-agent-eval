import sys
from pathlib import Path

# lets tests import helpers that live in tests/ (e.g. fake_llm.py)
sys.path.insert(0, str(Path(__file__).parent))
