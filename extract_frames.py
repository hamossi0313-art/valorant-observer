"""녹화 영상에서 일정 간격으로 프레임을 뽑아 PNG로 저장.

    python extract_frames.py VIDEO.mp4 --every 10 --out samples/frames
"""
from __future__ import annotations

import argparse
from pathlib import Path

import cv2

from capture import save_png


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--every", type=float, default=10.0, help="간격(초)")
    ap.add_argument("--start", type=float, default=0.0)
    ap.add_argument("--end", type=float, default=None)
    ap.add_argument("--out", default=str(Path(__file__).parent / "samples" / "frames"))
    args = ap.parse_args()

    cap = cv2.VideoCapture(args.video)
    if not cap.isOpened():
        raise SystemExit(f"영상을 열 수 없음: {args.video}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 60
    total = cap.get(cv2.CAP_PROP_FRAME_COUNT) / fps
    end = min(args.end or total, total)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    stem = Path(args.video).stem.replace(" ", "_")
    print(f"길이 {total:.0f}s, {fps:.0f}fps, {int(cap.get(3))}x{int(cap.get(4))}")

    t, n = args.start, 0
    while t <= end:
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
        ok, frame = cap.read()
        if not ok:
            break
        save_png(out / f"{stem}_{int(t):05d}s.png", frame)
        n += 1
        t += args.every
    print(f"{n}장 저장 → {out}")


if __name__ == "__main__":
    main()
