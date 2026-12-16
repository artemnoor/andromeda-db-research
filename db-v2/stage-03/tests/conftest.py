# -*- coding: utf-8 -*-
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
STAGE03 = HERE.parent
DBV2 = STAGE03.parent
REPO = DBV2.parent
VALIDATION = STAGE03 / "validation"
if str(VALIDATION) not in sys.path:
    sys.path.insert(0, str(VALIDATION))
if str(STAGE03) not in sys.path:
    sys.path.insert(0, str(STAGE03))
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
