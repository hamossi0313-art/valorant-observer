"""PoC 1: 게임 화면 캡처가 되는지, 몇 FPS가 나오는지 확인.

사용법:
    python poc_capture.py               # 5초 측정, 샘플 3장 저장
    python poc_capture.py --seconds 10 --monitor 1
"""
from __future__ import annotations

import argparse
import time
from pathlib import Path

import cv2
import numpy as np

from capture import Grabber, save_png

OUT = Path(__file__).parent / "captures"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seconds", type=float, default=5.0)
    ap.add_argument("--monitor", type=int, default=0, help="0부터 시작하는 모니터 번호")
    ap.add_argument("--backend", choices=["auto", "dxcam", "mss"], default="auto")
    ap.add_argument("--delay", type=float, default=3.0, help="시작 전 대기(게임 창으로 전환할 시간)")
    ap.add_argument("--list", action="store_true", help="모니터 목록만 출력")
    args = ap.parse_args()

    if args.list:
        import dxcam

        print(dxcam.output_info())
        return

    OUT.mkdir(exist_ok=True)
    g = Grabber(args.monitor, args.backend)
    print(f"[capture] 백엔드: {g.backend}")
    print(f"[capture] {args.delay:.0f}초 후 측정 시작. 게임 화면으로 전환하세요.")
    time.sleep(args.delay)

    frames, black, shape = 0, 0, None
    saved = 0
    t0 = time.perf_counter()
    next_save = t0
    while time.perf_counter() - t0 < args.seconds:
        f = g.grab()
        if f is None:
            continue
        frames += 1
        shape = f.shape
        if f.mean() < 2:  # 거의 완전 검정 = 캡처 차단/전체화면 문제 의심
            black += 1
        now = time.perf_counter()
        if saved < 3 and now >= next_save:
            p = OUT / f"capture_{saved + 1}.png"
            save_png(p, f)
            saved += 1
            next_save = now + args.seconds / 3
    elapsed = time.perf_counter() - t0
    g.close()

    fps = frames / elapsed if elapsed else 0
    print("\n===== 캡처 결과 =====")
    print(f"해상도      : {shape[1]}x{shape[0]}" if shape else "해상도      : (프레임 없음)")
    print(f"평균 FPS    : {fps:.1f}")
    print(f"검은 화면   : {black}/{frames} 프레임")
    print(f"샘플 저장   : {OUT}")
    if frames == 0 or black > frames * 0.5:
        print("판정        : ❌ 실패 — 창 모드/전체 창 모드로 바꾸거나 --backend mss 로 재시도")
    elif fps < 10:
        print("판정        : ⚠ 느림 — 동작은 하지만 FPS가 낮음")
    else:
        print("판정        : ✅ 통과")


if __name__ == "__main__":
    np.seterr(all="ignore")
    main()
