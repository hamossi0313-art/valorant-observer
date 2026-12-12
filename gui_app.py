"""관전 감독 패널 앱 (exe 진입점).

화면 오른쪽에 붙는 작은 창을 띄운다. 창 안은 HTML(ui/)이고,
버튼은 아래 Api 클래스를 통해 관전 엔진(engine.py)을 움직인다.

    python gui_app.py            # 패널 실행
    python gui_app.py --smoke    # 패키징 확인용: 창을 띄우고 3초 뒤 닫으며 결과 출력
"""
from __future__ import annotations

import os
import sys
import threading
import time
from pathlib import Path

import game_window as gw
import settings
import winput
from app_paths import RES_DIR, WORK_DIR
from engine import LOG_DIR, ObserverEngine

TITLE = "관전 감독"
PANEL_W = 384
PANEL_MAX_H = 900
EDITABLE = {"freecam_key", "freecam_exit_key", "dry_run", "auto_launch", "theme"}


class Api:
    """HTML 쪽에서 window.pywebview.api.<이름>() 으로 부르는 함수들."""

    def __init__(self, engine: ObserverEngine):
        self._engine = engine
        self._window = None
        self._review = {"running": False, "message": ""}

    # ---- 관전 ----
    def start(self):
        self._engine.start()

    def stop(self):
        self._engine.stop()

    def command(self, what: str):
        if what in ("auto", "freecam", "calibrate"):
            self._engine.request(what)

    def snapshot(self, since: int = 0) -> dict:
        return self._engine.snapshot(since)

    # ---- 설정 ----
    def get_settings(self) -> dict:
        cfg = {k: v for k, v in self._engine.cfg.items() if not k.startswith("_")}
        cfg["_keys"] = sorted(k for k in winput.SCANCODES if not k.isdigit())
        return cfg

    def set_setting(self, key: str, value):
        if key in EDITABLE:
            self._engine.update_settings(**{key: value})

    # ---- 기타 ----
    def open_logs(self):
        LOG_DIR.mkdir(exist_ok=True)
        os.startfile(LOG_DIR)

    def minimize(self):
        self._window.minimize()

    def close(self):
        self._engine.stop()
        self._window.destroy()

    # ---- 녹화 영상 확인 ----
    def make_review(self) -> dict:
        import webview
        if self._review["running"]:
            return {"started": False, "message": "이미 만드는 중이에요."}
        picked = self._window.create_file_dialog(
            webview.OPEN_DIALOG, file_types=("영상 파일 (*.mp4;*.mkv;*.mov;*.avi)", "모든 파일 (*.*)"))
        if not picked:
            return {"started": False, "message": ""}
        video = picked[0]
        out = WORK_DIR / "확인영상" / f"{Path(video).stem}_확인.mp4"
        threading.Thread(target=self._run_review, args=(video, out), daemon=True).start()
        return {"started": True}

    def _run_review(self, video: str, out: Path):
        import review
        self._review = {"running": True, "message": "확인 영상 만드는 중… 0%"}
        try:
            def prog(x):
                self._review["message"] = f"확인 영상 만드는 중… {int(x * 100)}%"
            final = review.render(video, str(out), progress=prog)
            self._review = {"running": False, "message": f"완료: {final.name} (폴더를 열었어요)"}
            os.startfile(final.parent)
        except Exception as e:  # noqa: BLE001
            self._review = {"running": False, "message": f"실패: {e}"}

    def review_status(self) -> dict:
        return dict(self._review)


def _place_panel() -> tuple[int, int, int, int]:
    """주 모니터 작업 영역 오른쪽 끝에 붙인다."""
    wa = gw.primary_work_area()
    h = min(PANEL_MAX_H, wa.h - 24)
    return wa.right - PANEL_W - 12, wa.top + 12, PANEL_W, h


def _after_shown(window, api: Api, smoke: bool):
    # 패널이 화면 캡처(우리 인식, OBS 디스플레이 캡처)에 찍히지 않게
    hwnd = None
    for _ in range(20):
        hwnd = gw.find_own_window(TITLE)
        if hwnd:
            break
        time.sleep(0.1)
    excluded = bool(hwnd) and gw.exclude_from_capture(hwnd)
    if smoke:
        time.sleep(3)
        ok = window.evaluate_js("typeof window.pywebview !== 'undefined' && !!document.getElementById('startBtn')")
        snap = api.snapshot()
        result = f"SMOKE ui={ok} capture_excluded={excluded} engine_state={snap['state']} work_dir={WORK_DIR}"
        print(result, flush=True)
        (WORK_DIR / "smoke_result.txt").write_text(result, encoding="utf-8")  # 창 모드 exe는 출력 창이 없음
        window.evaluate_js("window.pywebview.api.close()")  # 닫기 버튼과 같은 경로


def main():
    import webview

    smoke = "--smoke" in sys.argv
    gw.make_dpi_aware()
    engine = ObserverEngine()
    api = Api(engine)
    x, y, w, h = _place_panel()
    window = webview.create_window(
        TITLE, url=str(RES_DIR / "ui" / "index.html"), js_api=api,
        x=x, y=y, width=w, height=h, min_size=(340, 520),
        on_top=True, frameless=True, easy_drag=False, background_color="#0E1014",
    )
    api._window = window
    webview.start(_after_shown, (window, api, smoke),
                  storage_path=str(WORK_DIR / ".webview"), private_mode=False)
    engine.stop()


if __name__ == "__main__":
    main()
