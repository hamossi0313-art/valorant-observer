"""발로란트 실행: 라이엇 클라이언트 위치를 찾아 발로란트를 켠다."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

INSTALLS_JSON = Path(r"C:\ProgramData\Riot Games\RiotClientInstalls.json")
FALLBACKS = [
    Path(r"C:\Riot Games\Riot Client\RiotClientServices.exe"),
    Path(r"D:\Riot Games\Riot Client\RiotClientServices.exe"),
]


def find_riot_client() -> Path | None:
    """라이엇이 설치 때 남기는 RiotClientInstalls.json에서 클라이언트 경로를 읽는다."""
    try:
        data = json.loads(INSTALLS_JSON.read_text(encoding="utf-8"))
        # 발로란트에 연결된 클라이언트 → 기본 클라이언트 순으로
        for game_dir, client in data.get("associated_client", {}).items():
            if "valorant" in game_dir.lower() and Path(client).exists():
                return Path(client)
        for key in ("rc_live", "rc_default"):
            if data.get(key) and Path(data[key]).exists():
                return Path(data[key])
    except (OSError, ValueError):
        pass
    return next((p for p in FALLBACKS if p.exists()), None)


def launch_valorant() -> tuple[bool, str]:
    client = find_riot_client()
    if client is None:
        return False, "라이엇 클라이언트를 찾지 못했어요. 발로란트를 직접 켜 주세요."
    try:
        subprocess.Popen([str(client), "--launch-product=valorant", "--launch-patchline=live"],
                         cwd=str(client.parent), creationflags=subprocess.DETACHED_PROCESS)
    except OSError as e:
        return False, f"발로란트를 켜지 못했어요 ({e}). 직접 켜 주세요."
    return True, "발로란트를 켜는 중이에요. 로그인 창이 뜨면 로그인해 주세요."
