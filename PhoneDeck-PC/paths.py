import sys
from pathlib import Path
# next to the .exe when packaged, otherwise next to the source files
ROOT = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).parent
