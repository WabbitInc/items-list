"""Build the data folder from the project folder: py -3 convert.py"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from items_list.convert import main

if __name__ == "__main__":
    raise SystemExit(main())
