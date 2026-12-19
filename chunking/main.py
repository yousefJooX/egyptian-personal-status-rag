"""Kept so `cd chunking && python main.py` still works. The logic is in pipeline/chunk.py."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from pipeline.chunk import main

main([str(ROOT / "pipeline" / "books" / "personal_status.json")])
