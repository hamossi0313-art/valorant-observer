"""사용자 설정 (exe 옆 settings.json). 없으면 기본값으로 만들어 준다."""
from __future__ import annotations

import json

from app_paths import WORK_DIR

PATH = WORK_DIR / "settings.json"

DEFAULTS = {
    "_설명": "freecam_key = 발로란트 키 설정의 '프리캠(자유 시점) 전환' 키. "
            "비워 두면 F6은 자동 관전만 멈추고, 프리캠은 직접 켜면 됩니다. "
            "freecam_exit_key = 프리캠을 끄는 키 (비우면 freecam_key와 같음).",
    "freecam_key": "",
    "freecam_exit_key": "",
    "dry_run": False,        # 키를 누르지 않고 판단만 보기
    "auto_launch": True,     # 시작할 때 발로란트가 꺼져 있으면 켜기
    "theme": "system",       # system | light | dark
}


def load() -> dict:
    data = dict(DEFAULTS)
    if PATH.exists():
        try:
            data.update(json.loads(PATH.read_text(encoding="utf-8-sig")))
        except (OSError, ValueError) as e:
            print(f"⚠ settings.json을 읽지 못해 기본값을 씁니다: {e}")
    else:
        save(data)
    return data


def save(data: dict) -> None:
    try:
        PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        pass
