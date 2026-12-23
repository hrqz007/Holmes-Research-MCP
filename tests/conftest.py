"""Never read a developer's installed inventory, database or approval grants during tests."""

import os
import tempfile
from pathlib import Path

BOX = tempfile.TemporaryDirectory(prefix="hrm-offline-")
os.environ["LOCALAPPDATA"] = str(Path(BOX.name).resolve())
