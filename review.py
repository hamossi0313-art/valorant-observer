"""녹화 영상 → '이 프로그램이었다면 누구를 비췄을지' 표시한 확인 영상 + 기록(CSV).

    python review.py VIDEO.mp4 [--fps 10] [--out samples/review.mp4] [--start 0 --end 60]

화면 표시:
- 상단 바: 디렉터가 고른 플레이어 = 노란 테두리, 실제로 보고 있던 플레이어 = 흰 점선
- 왼쪽 아래 패널: 누를 키, 이유, 10명 점수 막대
"""
from __future__ import annotations

import argparse
import csv
import shutil
import tempfile
import time
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from director import Director
from perception import Perception
from topbar import BAR_W, SLOT_X

FONT_PATHS = ["C:/Windows/Fonts/malgunbd.ttf", "C:/Windows/Fonts/malgun.ttf"]


def _font(size: int):
    for p in FONT_PATHS:
        if Path(p).exists():
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def key_of(slot: int) -> str:
    return str((slot + 1) % 10)


def draw_overlay(frame, decision, perception, t, f_big, f_small):
    out = frame.copy()
    # 상단 바 표시
    if perception.observed is not None:
        x = SLOT_X[perception.observed]
        cv2.rectangle(out, (x - 8, 22), (x + BAR_W + 8, 86), (255, 255, 255), 1)
    if decision.target is not None:
        x = SLOT_X[decision.target]
        cv2.rectangle(out, (x - 10, 20), (x + BAR_W + 10, 88), (0, 230, 255), 3)

    # 패널
    px, py, pw, ph = 20, 560, 470, 220
    overlay = out.copy()
    cv2.rectangle(overlay, (px, py), (px + pw, py + ph), (20, 20, 20), -1)
    out = cv2.addWeighted(overlay, 0.75, out, 0.25, 0)
    # 점수 막대
    scores = decision.scores
    finite = [v for v in scores.values() if np.isfinite(v)]
    top = max(finite + [1.0])
    for i in range(10):
        v = scores.get(i, float("-inf"))
        bx = px + 20 + i * 44
        by = py + ph - 20
        col = (200, 200, 90) if i < 5 else (180, 90, 200)
        if i == decision.target:
            col = (0, 230, 255)
        if np.isfinite(v):
            h = int(70 * max(0.0, v) / top)
            cv2.rectangle(out, (bx, by - h), (bx + 30, by), col, -1)
        else:
            cv2.line(out, (bx, by - 10), (bx + 30, by), (90, 90, 90), 2)
    img = Image.fromarray(cv2.cvtColor(out, cv2.COLOR_BGR2RGB))
    d = ImageDraw.Draw(img)
    tgt = decision.target
    d.text((px + 20, py + 12), f"▶ 키 {key_of(tgt)}  (슬롯 {tgt})" if tgt is not None else "▶ -", font=f_big,
           fill=(255, 230, 0))
    d.text((px + 20, py + 62), decision.reason[:34], font=f_small, fill=(235, 235, 235))
    obs = perception.observed
    d.text((px + 20, py + 92), f"실제 시점: {('키 ' + key_of(obs)) if obs is not None else '?'}   {t:6.1f}s",
           font=f_small, fill=(170, 170, 170))
    for i in range(10):
        d.text((px + 28 + i * 44, py + ph - 18), key_of(i), font=f_small, fill=(200, 200, 200))
    return cv2.cvtColor(np.asarray(img), cv2.COLOR_RGB2BGR)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--fps", type=float, default=10.0)
    ap.add_argument("--out", default="samples/review.mp4")
    ap.add_argument("--start", type=float, default=0.0)
    ap.add_argument("--end", type=float, default=None)
    ap.add_argument("--scale", type=float, default=0.667, help="출력 영상 크기 비율")
    args = ap.parse_args()
    render(args.video, args.out, args.fps, args.start, args.end, args.scale)


def render(video: str, out: str, fps: float = 10.0, start: float = 0.0, end: float | None = None,
           scale: float = 0.667, progress=None) -> Path:
    """녹화 영상 → 확인 영상 + CSV. progress(0~1)를 주면 진행률을 알려 준다."""
    cap = cv2.VideoCapture(video)
    if not cap.isOpened():
        raise RuntimeError(f"영상을 열 수 없어요: {video}")
    vfps = cap.get(cv2.CAP_PROP_FPS) or 60
    total = cap.get(cv2.CAP_PROP_FRAME_COUNT) / vfps
    end = min(end or total, total)
    step = max(1, round(vfps / fps))
    out_fps = vfps / step
    cap.set(cv2.CAP_PROP_POS_MSEC, start * 1000)

    W, H = int(1920 * scale), int(1080 * scale)
    out_path = Path(out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    # VideoWriter는 한글 경로를 못 열 수 있어 시스템 임시 폴더에 쓴 뒤 옮긴다
    tmp_path = Path(tempfile.gettempdir()) / "_valorant_review_tmp.mp4"
    writer = cv2.VideoWriter(str(tmp_path), cv2.VideoWriter_fourcc(*"mp4v"), out_fps, (W, H))

    pc, d = Perception(), Director()
    f_big, f_small = _font(34), _font(20)
    log = []
    n, t0 = 0, time.perf_counter()
    idx = int(start * vfps)
    while True:
        ok = cap.grab()
        if not ok:
            break
        t = idx / vfps
        idx += 1
        if t > end:
            break
        if (idx - 1) % step:
            continue
        ok, frame = cap.retrieve()
        if not ok:
            break
        if frame.shape[1::-1] != (1920, 1080):  # 다른 해상도 녹화는 1080p 기준으로 맞춤
            frame = cv2.resize(frame, (1920, 1080), interpolation=cv2.INTER_AREA)
        gs = pc.update(frame, t)
        r = d.update(gs)
        vis = draw_overlay(frame, r, pc, t, f_big, f_small)
        writer.write(cv2.resize(vis, (W, H), interpolation=cv2.INTER_AREA))
        log.append([round(t, 2), gs.phase, r.target, key_of(r.target) if r.target is not None else "",
                    int(r.switched), r.reason, pc.observed])
        n += 1
        if progress and n % 20 == 0:
            progress(min(1.0, (t - start) / max(1e-6, end - start)))
        if n % 100 == 0:
            print(f"  {t:6.1f}s 처리 ({n / (time.perf_counter() - t0):.1f} 프레임/초)", flush=True)
    writer.release()

    final = out_path
    if final.exists():
        final.unlink()
    shutil.move(str(tmp_path), str(final))
    with open(final.with_suffix(".csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["time", "phase", "target_slot", "key", "switched", "reason", "observed_slot"])
        w.writerows(log)
    switches = sum(row[4] for row in log)
    print(f"완료: {n}프레임, 전환 {switches}회 → {final}")
    print("이벤트:")
    for e in pc.events:
        print(f"  {e.t:6.1f}s {e.kind:5} {e.text}")
    return final


if __name__ == "__main__":
    main()
