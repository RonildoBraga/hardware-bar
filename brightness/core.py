"""Older Loupedeck buttons and shortcuts run this file; the client does the work."""

import sys
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from brightness.client import main
    sys.exit(main())
