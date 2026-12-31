# SPDX-License-Identifier: LicenseRef-MITNC-1.0
import sys
from pathlib import Path

FROZEN = getattr(sys, "frozen", False)
ROOT = Path(sys.executable).parent if FROZEN else Path(__file__).resolve().parents[1]
RES = Path(sys._MEIPASS) / "resources" if FROZEN else ROOT / "resources"
DATA = ROOT / "data"
