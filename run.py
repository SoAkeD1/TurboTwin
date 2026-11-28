"""Convenience entry point that works from any folder:  python run.py serve"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from turbotwin.__main__ import main  # noqa: E402

if __name__ == "__main__":
    main()
