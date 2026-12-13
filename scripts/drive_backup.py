#!/usr/bin/env python3
"""Back up the project folder to Google Drive (owner: src/experiment/drive_backup.py)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from experiment.drive_backup import main

if __name__ == "__main__":
    sys.exit(main())
