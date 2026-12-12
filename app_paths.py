"""실행 위치 도우미: 개발 중(.py)과 패키징된 앱(.exe) 모두에서 같은 경로 규칙.

- RES_DIR: 읽기 전용 리소스(templates) — 앱에서는 PyInstaller 압축 해제 폴더
- WORK_DIR: 기록·결과물을 쓰는 곳 — 앱에서는 .exe 옆
"""
from __future__ import annotations

import sys
from pathlib import Path

FROZEN = getattr(sys, "frozen", False)
RES_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).parent))
WORK_DIR = Path(sys.executable).parent if FROZEN else Path(__file__).parent
