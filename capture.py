"""화면 캡처 모듈: dxcam(DXGI) 우선, 실패 시 mss로 대체."""
from __future__ import annotations

import time
from pathlib import Path

import cv2
import numpy as np


def save_png(path: str | Path, img: np.ndarray) -> None:
    """cv2.imwrite는 Windows 한글 경로에서 조용히 실패하므로 인코딩 후 직접 쓴다."""
    if img is None:
        raise ValueError(f"저장할 프레임이 없음: {path}")
    ok, buf = cv2.imencode(".png", img)
    if not ok:
        raise RuntimeError(f"PNG 인코딩 실패: {path}")
    buf.tofile(str(path))


class Grabber:
    def __init__(self, monitor: int = 0, backend: str = "auto"):
        self.monitor = monitor
        self.backend = None
        self._cam = None
        self._mss = None

        if backend in ("auto", "dxcam"):
            try:
                import dxcam

                self._cam = dxcam.create(output_idx=monitor, output_color="BGR")
                if self._cam is None:
                    raise RuntimeError("dxcam.create가 None을 반환")
                self.backend = "dxcam"
            except Exception as e:  # noqa: BLE001
                if backend == "dxcam":
                    raise
                print(f"[capture] dxcam 사용 불가 → mss로 대체 ({e})")

        if self.backend is None:
            import mss

            self._mss = mss.mss()
            # mss의 monitors[0]은 전체 가상 화면, 1부터 실제 모니터
            self._mon = self._mss.monitors[monitor + 1]
            self.backend = "mss"

    def grab(self, timeout: float = 1.0) -> np.ndarray | None:
        """BGR 프레임 하나를 반환. 화면 변화가 없으면 dxcam은 None을 줄 수 있어 잠시 재시도."""
        if self.backend == "dxcam":
            deadline = time.perf_counter() + timeout
            while time.perf_counter() < deadline:
                frame = self._cam.grab()
                if frame is not None:
                    self._last = frame
                    return frame
                time.sleep(0.005)
            return getattr(self, "_last", None)
        shot = self._mss.grab(self._mon)
        return np.asarray(shot)[:, :, :3].copy()

    def close(self):
        if self._cam is not None:
            try:
                self._cam.release()
            except Exception:  # noqa: BLE001
                pass
        if self._mss is not None:
            self._mss.close()
