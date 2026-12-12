"""관전 엔진: 시작 점검 → 키 맞추기 → 실시간 자동 관전.

UI(패널)와 명령줄(live.py)이 같은 엔진을 쓴다.
- start() / stop() 은 바로 돌아오고, 실제 일은 백그라운드 스레드가 한다.
- 화면에 보여 줄 내용은 snapshot()으로 꺼내 간다 (스레드 안전).
- 버튼 명령(자동 켜기/끄기, 프리캠, 다시 맞추기)은 요청 플래그로 받아서 루프 안에서 처리한다.
"""
from __future__ import annotations

import csv
import threading
import time
from dataclasses import asdict, dataclass
from datetime import datetime

import cv2
import numpy as np

import game_window as gw
import riot_launcher
import settings
import winput
from app_paths import WORK_DIR
from capture import Grabber
from digits import DigitReader
from director import Director
from feed import SituationFeed, key_name
import minimap
from layout import Alignment, find_alignment
from minimap import WIDE_ROI, find_badges, minimap_visible, roi_from_badges
from minimap_tracker import DEFAULT_KEY_TO_SLOT
from perception import Perception
from portraits import observed_slot, topbar_portraits
from topbar import read_topbar

LOG_DIR = WORK_DIR / "logs"
KEYS = "1234567890"
HUD_SIZE = (1920, 1080)            # 인식 좌표의 기준 해상도
GAME_WAIT = 240.0                  # 발로란트 창이 뜨기를 기다리는 최대 시간(초)


# ---------------------------------------------------------------- 점검 항목
@dataclass
class Check:
    id: str
    label: str
    status: str = "pending"        # pending | running | ok | warn | fail | wait
    detail: str = ""


CHECKS = [
    ("monitor", "화면 크기"),
    ("game", "발로란트 실행"),
    ("window", "게임 창 모드"),
    ("spectate", "리플레이·관전 화면"),
    ("layout", "화면 위치 맞추기"),
    ("minimap", "미니맵 숫자 표시"),
    ("calibrate", "키 ↔ 선수 맞추기"),
]


def feed_kind(line: str) -> str:
    """중계 문장 종류 (UI 색 구분용)."""
    if line.startswith("──"):
        return "phase"
    for word, kind in (("카메라", "camera"), ("킬 ", "kill"), ("사망", "kill"), ("클러치", "big"),
                       ("1대1", "big"), ("에이스", "big"), ("스파이크", "spike"), ("해체", "spike")):
        if word in line:
            return kind
    return "info"


def to_hud_size(frame: np.ndarray | None) -> np.ndarray | None:
    """16:9 다른 해상도면 1920x1080으로 맞춘다 (인식 좌표가 1080p 기준)."""
    if frame is None or frame.shape[1::-1] == HUD_SIZE:
        return frame
    return cv2.resize(frame, HUD_SIZE, interpolation=cv2.INTER_AREA)


class StopRequested(Exception):
    pass


# ---------------------------------------------------------------- 엔진
class ObserverEngine:
    def __init__(self, monitor: int = 0, fps: float = 10.0):
        self.monitor = monitor
        self.fps = fps
        self.cfg = settings.load()

        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._requests: set[str] = set()

        self.state = "idle"        # idle | checking | running
        self.message = "시작 버튼을 누르면 나머지는 알아서 할게요."
        self.checks = [Check(i, label) for i, label in CHECKS]
        self.feed: list[dict] = []
        self._feed_id = 0
        self.auto = True
        self.freecam = False
        self.key_to_slot = dict(DEFAULT_KEY_TO_SLOT)
        self.view: dict = {}       # 실시간 화면 정보 (선수, 대상 등)
        self.grabber: Grabber | None = None
        self.align = Alignment()   # 찍힌 화면 → 기준 좌표 (시작 점검에서 자동으로 맞춤)
        self._feed_file = None

    # ------------------------------------------------ 외부에서 부르는 것
    def start(self, **overrides) -> None:
        """overrides: 이번 실행에만 쓸 설정 (예: dry_run=True). 파일에는 저장하지 않는다."""
        with self._lock:
            if self._thread and self._thread.is_alive():
                return
            self._stop.clear()
            self._requests.clear()
            self.cfg = {**settings.load(), **overrides}
            self.checks = [Check(i, label) for i, label in CHECKS]
            self.auto, self.freecam = True, False
            self._thread = threading.Thread(target=self._main, name="observer", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def request(self, what: str) -> None:
        """'auto' | 'freecam' | 'calibrate' — 루프 안에서 처리."""
        with self._lock:
            self._requests.add(what)

    def update_settings(self, **changes) -> dict:
        with self._lock:
            self.cfg.update(changes)
            settings.save(self.cfg)
            return dict(self.cfg)

    def snapshot(self, since_feed: int = 0) -> dict:
        with self._lock:
            return {
                "state": self.state,
                "message": self.message,
                "checks": [asdict(c) for c in self.checks],
                "auto": self.auto,
                "freecam": self.freecam,
                "dry_run": bool(self.cfg.get("dry_run")),
                "view": dict(self.view),
                "feed": [f for f in self.feed if f["id"] > since_feed][-60:],
            }

    # ------------------------------------------------ 내부 도우미
    def _say(self, msg: str) -> None:
        with self._lock:
            self.message = msg

    def _check(self, cid: str, status: str, detail: str = "") -> None:
        with self._lock:
            for c in self.checks:
                if c.id == cid:
                    c.status, c.detail = status, detail

    def _post(self, lines: list[str], now: float | None = None) -> None:
        if not lines:
            return
        with self._lock:
            for line in lines:
                self._feed_id += 1
                self.feed.append({"id": self._feed_id, "text": line, "kind": feed_kind(line)})
            del self.feed[:-300]
        if self._feed_file:
            for line in lines:
                self._feed_file.write(line + "\n")

    def _take_requests(self) -> set[str]:
        with self._lock:
            r, self._requests = self._requests, set()
            return r

    def _sleep(self, sec: float) -> None:
        if self._stop.wait(sec):
            raise StopRequested

    def _grab_raw(self) -> np.ndarray | None:
        return to_hud_size(self.grabber.grab())

    def _grab(self) -> np.ndarray | None:
        return self.align.apply(self._grab_raw())

    def _find_layout(self, n: int = 4) -> Alignment | None:
        """몇 장 찍어 상단 바(체력바 10개)의 위치·크기를 찾는다."""
        frames = []
        for _ in range(n):
            frames.append(self._grab_raw())
            self._sleep(0.3)
        return find_alignment(frames)

    def _press(self, key: str) -> bool:
        """발로란트가 맨 앞일 때만 누른다. 우리 패널이 맨 앞이면 발로란트를 앞으로 돌려놓고 누른다."""
        if self.cfg.get("dry_run"):
            return False
        if not gw.foreground_is_game():
            if not (gw.foreground_is_ours() and gw.focus_game()):
                return False
        winput.tap(key)
        return True

    # ------------------------------------------------ 스레드 본체
    def _main(self) -> None:
        self._feed_file = None
        self.grabber = None
        try:
            with self._lock:
                self.state = "checking"
                self.view = {}
                self.message = "점검 중이에요…"
            self._preflight()
            with self._lock:
                self.state = "running"
            self._loop()
        except StopRequested:
            self._say("멈췄어요. 다시 시작하려면 시작 버튼을 누르세요.")
        except Exception as e:  # noqa: BLE001 — UI에 보여 주고 멈춘다
            self._say(f"오류로 멈췄어요: {e}")
            self._post([f"[오류] {type(e).__name__}: {e}"])
        finally:
            if self.grabber is not None:
                self.grabber.close()
            if self._feed_file:
                self._feed_file.close()
                self._feed_file = None
            with self._lock:
                self.state = "idle"

    # ------------------------------------------------ 1) 시작 점검
    def _preflight(self) -> None:
        # 화면 크기
        self._check("monitor", "running")
        mon = gw.primary_monitor()
        if (mon.w, mon.h) == HUD_SIZE:
            self._check("monitor", "ok", "1920 × 1080")
        elif abs(mon.w / mon.h - 16 / 9) < 0.01:
            self._check("monitor", "warn", f"{mon.w} × {mon.h} — 1080p로 맞춰 읽어요 (정확도가 조금 낮을 수 있어요)")
        else:
            self._check("monitor", "fail", f"{mon.w} × {mon.h}는 16:9가 아니에요. 주 모니터를 16:9로 바꿔 주세요.")
            raise StopRequested

        # 발로란트 실행
        self._check("game", "running")
        hwnd = gw.find_game_window()
        if hwnd is None:
            if self.cfg.get("auto_launch", True):
                ok, msg = riot_launcher.launch_valorant()
                self._check("game", "wait" if ok else "fail", msg)
                self._say(msg)
            else:
                self._check("game", "wait", "발로란트를 켜 주세요.")
                self._say("발로란트를 켜 주세요. 켜지면 자동으로 이어서 진행해요.")
            deadline = time.perf_counter() + GAME_WAIT
            while hwnd is None:
                if time.perf_counter() > deadline:
                    self._check("game", "fail", "발로란트 창이 뜨지 않았어요. 켜고 다시 시작해 주세요.")
                    raise StopRequested
                self._sleep(1.0)
                hwnd = gw.find_game_window()
            self._sleep(3.0)  # 창이 막 떴을 때는 크기가 바뀌는 중일 수 있음
        self._check("game", "ok", "실행 중")

        # 창 모드
        self._check("window", "running")
        info = gw.game_window_info(hwnd)
        if info and info.on_primary and info.fills_monitor and not info.has_caption:
            self._check("window", "ok", "주 모니터 · 전체 창 모드")
        elif info and not info.on_primary:
            self._check("window", "warn", "게임이 주 모니터에 없어요. 게임을 주 모니터로 옮겨 주세요.")
        else:
            self._check("window", "warn", "창 모드예요. 화면 위치는 자동으로 맞추지만, 설정 → 비디오 → 일반 → 디스플레이 모드를 '전체 창 모드'로 바꾸면 가장 정확해요.")

        self.grabber = Grabber(self.monitor)

        # 리플레이·관전 화면 + 화면 위치 맞추기
        # 상단 바(선수 10명 체력바)를 화면 전체에서 찾는다. 찾으면 관전 화면이 열린 것이고,
        # 찾은 위치·크기로 창 모드/여백/다른 해상도를 자동 보정한다.
        self._check("spectate", "running")
        self._check("layout", "running")
        minimap.set_roi(None)
        found = self._find_layout()
        if found is None:
            self._check("spectate", "wait", "리플레이나 관전 화면을 열어 주세요. 열리면 자동으로 이어서 진행해요.")
            self._check("layout", "pending")
            self._say("리플레이(경력 → 경기 → 리플레이)나 관전 화면을 열어 주세요.")
            while found is None:
                self._sleep(1.0)
                found = self._find_layout()
        self.align = found
        self._check("spectate", "ok", "관전 화면 확인")
        if found.scale < 0.75:
            self._check("layout", "warn", f"{found.describe()} — 게임 화면이 작아서 인식이 덜 정확할 수 있어요. "
                                          "전체 창 모드를 권장해요.")
        else:
            self._check("layout", "ok", found.describe())

        # 미니맵 숫자 표시
        self._check("minimap", "running")
        self._wait_minimap_digits()

        # 키 맞추기
        self._calibrate_step()
        self._say("자동 관전 중이에요. F8 멈춤 · F6 프리캠 · F7 다시 맞추기")

    def _wait_minimap_digits(self) -> None:
        reader = DigitReader()
        warned = False
        no_badge_rounds = 0
        while True:
            badges = read = 0
            for _ in range(10):  # 약 2초 동안 모아서 판단
                f = self._grab()
                if f is not None and minimap_visible(f):
                    for b in find_badges(f):
                        badges += 1
                        read += reader.read(b.crop)[0] is not None
                self._sleep(0.2)
            if badges >= 10 and read / badges >= 0.25:
                self._check("minimap", "ok", "숫자가 보여요")
                return
            if badges < 10 and self._find_minimap(reader):
                continue  # 미니맵이 다른 자리/크기라 영역을 옮겼음 → 다시 확인
            if badges < 10:
                # 미니맵이 안 보이는 장면(라운드 전환 등)일 수 있어 잠깐 기다린다
                no_badge_rounds += 1
                if no_badge_rounds < 5:
                    self._check("minimap", "wait", "미니맵이 보이는 장면을 기다리는 중이에요.")
                else:
                    self._check("minimap", "fail", "미니맵에서 선수 번호를 못 찾았어요. 설정(ESC) → 일반 → 미니맵 → "
                                "'미니맵에 플레이어 키 설정 표시'를 켜고, 미니맵이 가려지지 않았는지 봐 주세요.")
                continue
            no_badge_rounds = 0
            if not warned:
                self._say("미니맵에 선수 번호가 안 보여요. 설정을 바꾸면 자동으로 이어서 진행해요.")
                warned = True
            self._check("minimap", "fail",
                        "설정(ESC) → 일반 → 미니맵 → '미니맵에 플레이어 키 설정 표시'를 켜 주세요.")

    def _find_minimap(self, reader: DigitReader) -> bool:
        """기본 자리에서 배지를 못 찾으면 넓게 찾아보고, 찾으면 미니맵 영역을 그쪽으로 옮긴다."""
        points, read = [], 0
        for _ in range(8):
            f = self._grab()
            if f is not None:
                for b in find_badges(f, WIDE_ROI, check_visible=False):
                    points.append((b.x, b.y))
                    read += reader.read(b.crop)[0] is not None
            self._sleep(0.2)
        if len(points) < 10 or read / len(points) < 0.25:
            return False
        roi = roi_from_badges(points)
        if roi == minimap.get_roi():
            return False
        minimap.set_roi(roi)
        self._check("layout", "ok", f"{self.align.describe()} · 미니맵 영역 자동 조정")
        return True

    def _calibrate_step(self) -> None:
        if self.cfg.get("dry_run"):
            self._check("calibrate", "ok", "판단만 보기 모드 — 기본 순서 사용")
            return
        self._check("calibrate", "running", "발로란트를 앞으로 가져와서 1~0을 한 번씩 눌러 봐요.")
        self._say("키 맞추는 중… 잠깐만 기다려 주세요.")
        if not gw.focus_game():
            self._sleep(0.5)
            if not gw.focus_game():
                self._check("calibrate", "warn", "게임을 앞으로 가져오지 못해 기본 순서로 시작해요. (F7로 다시 맞추기)")
                return
        mapping, good = self._calibrate()
        self.key_to_slot = mapping
        if good:
            self._check("calibrate", "ok", "10명 모두 확인")
        else:
            self._check("calibrate", "warn", "일부만 확인돼 기본 순서로 시작해요. (F7로 다시 맞추기)")

    def _calibrate(self, wait: float = 0.8) -> tuple[dict[str, int], bool]:
        """1~0을 하나씩 눌러 왼쪽 아래 초상이 누구인지 보고 키→선수 표를 만든다."""
        mapping = {}
        for k in KEYS:
            if not self._press(k):
                break
            self._sleep(wait)
            f = self._grab()
            slot, score = observed_slot(f, topbar_portraits(f))
            if score >= 0.5:
                mapping[k] = slot
        if len(mapping) < 8 or len(set(mapping.values())) < len(mapping):
            return dict(DEFAULT_KEY_TO_SLOT), False
        for k, v in DEFAULT_KEY_TO_SLOT.items():
            mapping.setdefault(k, v)
        return mapping, True

    # ------------------------------------------------ 2) 실시간 관전
    def _loop(self) -> None:
        LOG_DIR.mkdir(exist_ok=True)
        stamp = f"{datetime.now():%Y%m%d_%H%M%S}"
        self._feed_file = open(LOG_DIR / f"feed_{stamp}.txt", "w", encoding="utf-8-sig", buffering=1)
        with open(LOG_DIR / f"live_{stamp}.csv", "w", newline="", encoding="utf-8-sig") as logf:
            log = csv.writer(logf)
            log.writerow(["time", "phase", "target_slot", "key", "switched", "pressed", "reason", "observed_slot"])
            self._run_loop(log)

    def _run_loop(self, log) -> None:
        slot_to_key = {v: k for k, v in self.key_to_slot.items()}
        pc = Perception(key_to_slot=self.key_to_slot)
        d = Director()
        situ = SituationFeed(slot_to_key)
        period = 1.0 / self.fps
        t0 = time.perf_counter()
        pending_check: tuple[float, int] | None = None
        self._post(["── 자동 관전 시작 ──"])

        while not self._stop.is_set():
            loop_t = time.perf_counter()
            now = loop_t - t0

            # 버튼·단축키 요청
            reqs = self._take_requests()
            if winput.is_pressed("f10"):
                raise StopRequested
            for key, name in (("f8", "auto"), ("f6", "freecam"), ("f7", "calibrate")):
                if winput.is_pressed(key):
                    while winput.is_pressed(key):
                        time.sleep(0.02)
                    reqs.add(name)

            if "auto" in reqs:
                with self._lock:
                    self.auto = not self.auto
                self._post([f"── 자동 관전 {'켜짐' if self.auto else '멈춤'} ──"])
            if "freecam" in reqs:
                pending_check = self._toggle_freecam(d, slot_to_key, now)
            if "calibrate" in reqs and not self.freecam:
                self._post(["── 화면 위치·키 다시 맞추는 중 ──"])
                found = self._find_layout()
                if found is not None:
                    self.align = found
                    self._check("layout", "ok", found.describe())
                if gw.focus_game():
                    self.key_to_slot, good = self._calibrate()
                    slot_to_key = {v: k for k, v in self.key_to_slot.items()}
                    pc.mm.key_to_slot = self.key_to_slot
                    situ.slot_to_key = slot_to_key
                    self._post([f"── 키 맞추기 {'완료' if good else '일부 실패 — 기본 순서 사용'} ──"])

            frame = self._grab()
            if frame is None:
                self._sleep(period)
                continue
            gs = pc.update(frame, now, read_observed=True)
            r = d.update(gs)
            self._post(situ.update(gs, r, pc.events, now))

            pressed = ""
            if r.switched and r.target is not None and self.auto and not self.freecam and gs.phase != "end":
                key = slot_to_key.get(r.target)
                if key and self._press(key):
                    pressed = key
                    pending_check = (now + 0.8, r.target)

            # 눌렀는데 화면이 안 바뀌었으면 한 번 더
            if pending_check and now >= pending_check[0] and not self.freecam:
                want = pending_check[1]
                pending_check = None
                if pc.observed is not None and pc.observed != want:
                    key = slot_to_key.get(want)
                    if key and self._press(key):
                        self._post([f"  ↻ 전환이 안 돼서 {key_name(want, slot_to_key)} 다시 누름"])

            log.writerow([round(now, 2), gs.phase, r.target, slot_to_key.get(r.target, ""), int(r.switched),
                          pressed, r.reason, pc.observed])
            self._publish_view(gs, r, pc, slot_to_key, now)

            dt = time.perf_counter() - loop_t
            if dt < period:
                self._sleep(period - dt)

    def _toggle_freecam(self, d: Director, slot_to_key: dict, now: float):
        on_key = (self.cfg.get("freecam_key") or "").lower() or None
        off_key = (self.cfg.get("freecam_exit_key") or "").lower() or on_key
        on_key = on_key if on_key in winput.SCANCODES else None
        off_key = off_key if off_key in winput.SCANCODES else None
        with self._lock:
            self.freecam = not self.freecam
        if self.freecam:
            if on_key:
                self._press(on_key)
            self._post(["── 프리캠 (자동 관전 멈춤) ──"])
            return None
        if off_key:
            self._press(off_key)
            time.sleep(0.3)
        back = d.current
        key = slot_to_key.get(back) if back is not None else None
        pending = None
        if key and self._press(key):
            pending = (now + 0.8, back)
        d.last_switch_at = now  # 돌아온 직후엔 최소 유지 시간 적용
        self._post([f"── 프리캠 끝 → {key_name(back, slot_to_key)} ──"])
        return pending

    def _publish_view(self, gs, r, pc: Perception, slot_to_key: dict, now: float) -> None:
        players = []
        for p in gs.players:
            sc = r.scores.get(p.idx, float("-inf"))
            players.append({
                "slot": p.idx,
                "key": slot_to_key.get(p.idx, "?"),
                "team": p.team,
                "alive": p.alive,
                "hp": pc.hp[p.idx],
                "score": None if sc == float("-inf") else round(sc),
                "tags": r.tags.get(p.idx, []),
                "kills": p.round_kills,
            })
        with self._lock:
            self.view = {
                "time": round(now, 1),
                "phase": gs.phase,
                "target": r.target,
                "target_key": slot_to_key.get(r.target) if r.target is not None else None,
                "observed": pc.observed,
                "reason": r.reason,
                "alive": [gs.alive_count(0), gs.alive_count(1)],
                "players": players,
            }
