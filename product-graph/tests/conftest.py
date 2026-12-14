import sys
from pathlib import Path

# pg/ is a folder of scripts, not a package: put it on the path for the tests.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pg"))
