"""Run in Python isolated mode, independent of the caller's current directory."""
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    try:
        from portguard.__main__ import main
        sys.exit(main())
    except ModuleNotFoundError as exc:
        print("Missing review dependency " + str(exc.name) +
              ". Install portguard/requirements.txt in the active virtual environment.",
              file=sys.stderr)
        sys.exit(2)
