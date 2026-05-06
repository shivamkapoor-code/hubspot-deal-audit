import sys
from pathlib import Path

# Python 3.14 skips _*.pth files; add src to path explicitly for test discovery.
sys.path.insert(0, str(Path(__file__).parent / "src"))
