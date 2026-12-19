"""Kept so `python data/check_chunks.py` still works. The logic is in pipeline/check.py."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from pipeline.check import main

sys.exit(main(ROOT / "data" / "chunks.json"))
