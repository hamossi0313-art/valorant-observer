# 관전 감독 (Valorant Auto-Observer)

발로란트 관전(리플레이 / 옵저버) 화면을 보고 **지금 가장 볼 만한 선수로 관전 키를 자동으로 누르는** 프로그램.
게임 메모리는 건드리지 않음 — 화면 캡처 + 화면 인식 + 키 입력만 사용.

## ⬇️ 내려받기
**[최신 버전 내려받기 (Releases)](https://github.com/hamossi0313-art/valorant-observer/releases/latest)** →
`ValorantObserver-v*.zip` 받기 → 압축 풀고 `ValorantObserver.exe` 실행.

## 쓰는 법 (앱)
1. `ValorantObserver.exe` 실행 → 관리자 권한 '예'
   ('Windows의 PC 보호'가 뜨면 **추가 정보 → 실행**)
2. 화면 오른쪽에 **관전 감독** 패널이 뜨면 **[관전 시작]** 한 번 누르기
3. 나머지는 자동:
   - 화면 크기 확인 → 발로란트가 꺼져 있으면 켜기 → 창 모드 확인
   - 리플레이·관전 화면이 열릴 때까지 기다림 (열어 달라고 안내)
   - **화면 위치 맞추기**: 상단 바(체력바 10개)를 화면 전체에서 찾아 크기·위치를 재고,
     창 모드·제목 표시줄·검은 여백·다른 해상도여도 1080p 기준 좌표로 자동 보정.
     미니맵이 기본 자리에 없으면 번호 배지를 넓게 찾아 미니맵 영역도 옮김. (F7 다시 맞추기 때도 다시 잼)
   - 미니맵 선수 번호가 보이는지 확인 (꺼져 있으면 켜는 위치를 안내하고, 켜지면 이어서 진행)
   - 발로란트를 앞으로 가져와 1~0을 눌러 키 ↔ 선수 맞추기
   - 자동 관전 시작

직접 해야 하는 것: **리플레이 고르기**, (처음 한 번) **미니맵 키 표시 켜기**, (원하면) **프리캠 키 등록**.

### 패널
| 영역 | 내용 |
|---|---|
| 시작 점검 | 각 단계 진행/문제와 고치는 방법. 관전 중엔 문제 있는 항목만 보임 |
| 지금 비추는 선수 | 키 번호, 팀, 이유 (클러치·빈사 등) |
| 자동 / 프리캠 / 다시 맞추기 | 단축키 F8 / F6 / F7 과 같음. F10 = 정지 |
| 선수 현황 | 10명 체력, 점수, 사망. 빨간 테두리 = 비추는 선수, 점 = 실제 화면 |
| 상황 중계 | 킬, 클러치, 스파이크, 카메라 전환 이유 (최신이 위) |
| 설정 | 프리캠 키 등록, 판단만 보기, 발로란트 자동 실행, 녹화 영상 확인, 기록 폴더 |

- 패널은 항상 위에 떠 있지만 **화면 캡처에는 안 찍힘** (인식과 OBS 디스플레이 캡처에 영향 없음).
- 패널 버튼을 누르면 발로란트로 자동으로 포커스를 돌려놓고 키를 누름.
- 기록: exe 옆 `logs\` (`live_*.csv` 전환 기록, `feed_*.txt` 상황 중계). 설정: exe 옆 `settings.json`.
- 1920×1080이 아닌 16:9 모니터는 1080p로 맞춰 읽음 (정확도가 조금 낮을 수 있음).

## 개발
```powershell
cd valorant-observer
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe gui_app.py                     # 패널
.\.venv\Scripts\python.exe live.py --dry-run --no-launch  # 명령줄 (디버깅)
.\.venv\Scripts\python.exe review.py 영상.mp4              # 녹화 영상 → 확인 영상
```
UI만 브라우저로 보기: `ui\index.html?demo` (가짜 데이터).

### 구조
| 파일 | 역할 |
|---|---|
| `gui_app.py` | 패널 앱 진입점 (창 위치, 캡처 제외, UI ↔ 엔진 연결) |
| `ui/` | 패널 화면 (index.html, style.css, app.js, 글꼴) |
| `engine.py` | 시작 점검 → 키 맞추기 → 실시간 자동 관전 (백그라운드 스레드) |
| `game_window.py` | 발로란트 창 찾기·앞으로, 모니터·창 모드 확인, 캡처 제외 |
| `riot_launcher.py` | 라이엇 클라이언트로 발로란트 실행 |
| `live.py` | 명령줄 실행기 (엔진 사용) |
| `review.py` | 녹화 영상에 판단 결과를 덧그린 확인 영상 |
| `perception.py` | 인식 모듈을 묶어 디렉터용 상태로 변환 |
| `director.py` | 점수 매기기 + 전환 규칙 (`Config`에서 수치 조정) |
| `feed.py` | 상황 중계 문장 |
| `layout.py` | 화면 위치 자동 맞추기 (상단 바로 크기·위치 측정 → 기준 좌표로 보정) |
| `topbar.py`, `minimap*.py`, `digits.py`, `hud_state.py`, `portraits.py` | 화면 인식 |
| `capture.py`, `winput.py` | 화면 캡처, 키 입력 |
| `settings.py` | settings.json 읽기/쓰기 |

## 디렉터 점수
| 상황 | 점수 |
|---|---|
| 클러치 (1 vs 2+) | +100 |
| 스파이크 설치/해체 | +80 |
| 교전 (2초 내 피격) | +60 |
| 킬 (3초 내) | +40, 라운드 2킬째부터 킬당 +15 |
| 적 근접 (미니맵) | +20~40 |
| 1대1 결전 (양 팀 1명씩) | +90 |
| 빈사 교전 (체력 30% 이하로 교전) | +25 |
| 수적 열세인데 교전 | +20 |
| 다대일 (근처 적 2명 이상) | +20 |
| 라운드 첫 킬 | 킬 점수에 +20 |
| 멀티킬 진행 (3킬 / 4킬 이상, 살아 있는 동안 계속) | +25 / +45 |
| 트레이드 기회 (근처 팀원이 3초 내 사망 + 적 근접) | +30 |
| 설치 후 스파이크 근처 (리테이크/사수) | +25, 설치 30초 후 막판이면 +20 더 |
| 막판 해체 (설치 30초 후 해체 중) | 스파이크 점수에 +40 |

- 최소 6초 유지, 45점 이상 차이가 1초 넘게 계속돼야 전환 (순간 반짝 무시)
- 구매 시간: 양 팀 선수를 4초씩 번갈아 돌아가며 보여 줌
- 바로 전환: 클러치 시작 / 스파이크 시작 / 1대1 시작 — 단, 방금 넘긴 뒤 2초는 기다리고, 스파이크는 10초 안에 다시 끌려가지 않음
- 보던 선수가 죽으면 죽는 장면을 1.5초 보여 준 뒤 넘김

## 사망 판정
체력바가 안 보이고 **초상도 흐려진**(팀색 배경에 묻혀 윤곽이 사라짐) 상태가 0.6초 계속될 때만 사망.
체력바만 보면 아주 적은 체력·밝은 배경·잠깐 가림에도 사망으로 오판한다. 사망 처리된 선수가
1초 이상 또렷이 살아 보이면 되살림 (세이지 부활 등). 죽은 지 5초 안에 되살아나면 오판으로 보고 킬 기록을 되돌린다.

## 테스트
```powershell
.\.venv\Scripts\python.exe -m unittest test_director test_hud_phase test_layout -v   # 전환 규칙, 라운드 단계, 화면 위치
.\.venv\Scripts\python.exe simulate.py                     # 가상 라운드
.\.venv\Scripts\python.exe portraits.py                    # 관전 대상 판별 (키 테스트 스크린샷 10장)
```

## 빌드 (exe 만들기)
```powershell
.\.venv\Scripts\python.exe -m PyInstaller --noconfirm --onefile --windowed --uac-admin --name ValorantObserver --icon ui/icon.ico --add-data "templates;templates" --add-data "ui;ui" gui_app.py
```

## 라이선스 · 주의
- 글꼴: IBM Plex Sans KR / Mono (SIL Open Font License, `ui/fonts/OFL.txt`)
- 라이엇 게임즈와 관련 없는 개인 프로젝트입니다. 게임 파일·메모리는 건드리지 않고 화면과 키 입력만 씁니다.
