"""PoC 2: 옵저버 모드에서 가상 키 입력으로 플레이어 전환이 되는지 확인.

동작:
  1) 실행 후 발로란트 옵저버 화면으로 전환
  2) F8을 누르면 테스트 시작 (F10 = 언제든 중단)
  3) 지정한 키를 하나씩 입력하고, 입력 전후 화면을 저장 + 변화량을 계산

사용법:
    python poc_input.py                       # 기본: 1~0 키
    python poc_input.py --keys 1,2,3 --gap 2  # 키/간격 변경
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import cv2
import numpy as np

import winput
from capture import Grabber, save_png

OUT = Path(__file__).parent / "captures" / "input_test"
CHANGE_THRESHOLD = 12.0  # 화면 평균 변화량이 이 이상이면 '전환됨'으로 판단


def frame_diff(a: np.ndarray, b: np.ndarray) -> float:
    # 작게 줄여서 비교 (노이즈·작은 움직임 영향 감소)
    sa = cv2.resize(a, (320, 180), interpolation=cv2.INTER_AREA).astype(np.int16)
    sb = cv2.resize(b, (320, 180), interpolation=cv2.INTER_AREA).astype(np.int16)
    return float(np.abs(sa - sb).mean())


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--keys", default="1,2,3,4,5,6,7,8,9,0")
    ap.add_argument("--gap", type=float, default=1.5, help="키 사이 간격(초)")
    ap.add_argument("--monitor", type=int, default=0)
    args = ap.parse_args()

    keys = [k.strip().lower() for k in args.keys.split(",") if k.strip()]
    bad = [k for k in keys if k not in winput.SCANCODES]
    if bad:
        sys.exit(f"지원하지 않는 키: {bad}")

    OUT.mkdir(parents=True, exist_ok=True)
    g = Grabber(args.monitor)
    print(f"[input] 캡처 백엔드: {g.backend} / 관리자 권한: {'예' if winput.is_admin() else '아니오'}")
    print(f"[input] 테스트 키: {' '.join(keys)}")
    print("[input] 발로란트 옵저버 화면으로 전환한 뒤 F8을 누르세요. (F10 = 중단)")

    while not winput.is_pressed("f8"):
        if winput.is_pressed("f10"):
            sys.exit("중단됨")
        time.sleep(0.03)
    while winput.is_pressed("f8"):  # F8 떼기 대기
        time.sleep(0.02)

    title = winput.foreground_title()
    print(f"[input] 시작! 현재 활성 창: '{title}'")
    if "valorant" not in title.lower():
        print("[input] ⚠ 활성 창이 발로란트가 아닌 것 같습니다. 그래도 진행합니다.")

    results = []
    for k in keys:
        if winput.is_pressed("f10"):
            print("[input] F10 → 중단")
            break
        before = g.grab()
        try:
            winput.tap(k)
            err = None
        except OSError as e:
            err = str(e)
        time.sleep(0.6)  # 카메라 전환 애니메이션 대기
        after = g.grab()
        d = frame_diff(before, after) if before is not None and after is not None else -1
        if before is not None:
            save_png(OUT / f"key_{k}_before.png", before)
        if after is not None:
            save_png(OUT / f"key_{k}_after.png", after)
        ok = err is None and d >= CHANGE_THRESHOLD
        results.append((k, d, err, ok))
        print(f"  키 {k:>5} → 변화량 {d:6.1f} {'✅' if ok else '❓'} {err or ''}")
        time.sleep(max(0.0, args.gap - 0.6))
    g.close()

    print("\n===== 입력 결과 =====")
    changed = sum(1 for r in results if r[3])
    errors = sum(1 for r in results if r[2])
    print(f"화면 전환 감지: {changed}/{len(results)}  /  SendInput 오류: {errors}")
    print(f"전후 스크린샷 : {OUT}")
    if errors:
        print("판정: ❌ 입력 자체가 차단됨 → 관리자 권한으로 재실행해 보세요")
    elif changed == 0:
        print("판정: ❌ 입력은 보냈지만 화면 변화 없음 → 키 배치가 다르거나 게임이 가상 입력을 무시")
    elif changed < len(results):
        print("판정: ⚠ 일부만 전환 — 스크린샷으로 어떤 키가 누구에 대응하는지 확인 필요")
    else:
        print("판정: ✅ 통과")


if __name__ == "__main__":
    main()
