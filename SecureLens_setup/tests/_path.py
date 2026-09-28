"""tests/ 스크립트를 `python tests\\stepN_xxx.py` 로 바로 실행할 수 있도록 프로젝트 루트를 import 경로에 추가."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
