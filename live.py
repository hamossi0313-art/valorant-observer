"""명령줄 실행기 (개발·디버깅용). 일반 사용은 패널 앱(gui_app.py)을 쓰세요.

    python live.py              # 점검 → 키 맞추기 → 자동 관전
    python live.py --dry-run    # 키는 누르지 않고 판단만
    python live.py --seconds 60 # 60초 뒤 자동 종료

단축키: F8 자동 켜기/멈춤 · F6 프리캠 · F7 다시 맞추기 · F10 종료
"""
from __future__ import annotations

import argparse
import sys
import time

import game_window as gw
from engine import ObserverEngine


def main() -> None:
    for st in (sys.stdout, sys.stderr):  # cp949 콘솔에서도 죽지 않게
        try:
            st.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--fps", type=float, default=10.0)
    ap.add_argument("--monitor", type=int, default=0)
    ap.add_argument("--no-launch", action="store_true", help="발로란트가 꺼져 있어도 켜지 않음")
    ap.add_argument("--seconds", type=float, default=0, help="이 시간 후 자동 종료 (0 = 계속)")
    args = ap.parse_args()

    gw.make_dpi_aware()
    eng = ObserverEngine(monitor=args.monitor, fps=args.fps)
    overrides = {"dry_run": True} if args.dry_run else {}
    if args.no_launch:
        overrides["auto_launch"] = False
    eng.start(**overrides)

    t0, last_feed, last_checks = time.perf_counter(), 0, None
    try:
        while True:
            snap = eng.snapshot(last_feed)
            checks = [(c["label"], c["status"], c["detail"]) for c in snap["checks"]]
            if checks != last_checks:
                for label, status, detail in checks:
                    print(f"  [{status:7}] {label}  {detail}")
                print(f"  → {snap['message']}\n")
                last_checks = checks
            for f in snap["feed"]:
                print(f["text"])
                last_feed = f["id"]
            if snap["state"] == "idle" and time.perf_counter() - t0 > 1.0:
                break
            if args.seconds and time.perf_counter() - t0 > args.seconds:
                eng.stop()
            time.sleep(0.2)
    except KeyboardInterrupt:
        eng.stop()
    print(eng.snapshot()["message"])


if __name__ == "__main__":
    main()
