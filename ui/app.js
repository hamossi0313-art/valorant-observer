/* 관전 감독 패널: 파이썬 엔진 상태를 0.2초마다 받아 화면에 그린다.
 * 앱 안에서는 window.pywebview.api 를, 브라우저로 열면(?demo) 가짜 데이터를 쓴다. */
"use strict";

const $ = (id) => document.getElementById(id);
const STATE_TEXT = { idle: "대기", checking: "점검 중", running: "자동 관전" };
const CHECK_ICON = { ok: "✓", warn: "!", fail: "✕", pending: "·" };
const HOT_TAGS = new Set(["클러치", "1대1", "스파이크", "막판 해체", "에이스 도전", "멀티킬", "빈사", "트레이드"]);

let api = null;
let lastFeedId = 0;
let lastTarget = null;
let checksCollapsed = false;
let supportedKeys = [];

/* ---------------- 그리기 ---------------- */
function render(s) {
  document.body.dataset.state = s.state;
  $("statePill").textContent = s.freecam ? "프리캠" : (s.state === "running" && !s.auto ? "멈춤" : STATE_TEXT[s.state]);
  $("message").textContent = s.message;

  const label = $("startBtn").querySelector(".start-label");
  const sub = $("startBtn").querySelector(".start-sub");
  if (s.state === "idle") { label.textContent = "관전 시작"; sub.textContent = "점검부터 키 맞추기까지 자동으로"; }
  else { label.textContent = "정지"; sub.textContent = s.state === "checking" ? "점검을 멈춰요" : "F10"; }

  // 자동 관전 중에는 점검 카드를 문제 있을 때만 보여 준다
  const trouble = s.checks.some((c) => ["fail", "wait"].includes(c.status));
  $("checksCard").hidden = (s.state === "idle" && s.checks.every((c) => c.status === "pending"))
                          || (s.state === "running" && !trouble);
  renderChecks(s.checks, s.state);
  renderNow(s);
  renderTeams(s.view);
  renderFeed(s.feed);

  const running = s.state === "running";
  $("autoBtn").classList.toggle("on", running && s.auto && !s.freecam);
  $("freecamBtn").classList.toggle("on", running && s.freecam);
  for (const id of ["autoBtn", "freecamBtn", "calBtn"]) $(id).disabled = !running;
  $("calBtn").disabled = !running || s.freecam || s.dry_run;
}

function renderChecks(checks, state) {
  // 자동 관전 중에는 문제 있는 항목만 보이게 접는다
  const collapsed = checksCollapsed || (state === "running" && !checks.some((c) => c.status === "fail"));
  $("checks").classList.toggle("checks-collapsed", collapsed);
  $("checksToggle").textContent = collapsed ? "펼치기" : "접기";
  $("checks").innerHTML = checks.map((c) => `
    <li class="check" data-s="${c.status}">
      <span class="check-icon">${CHECK_ICON[c.status] || ""}</span>
      <span class="check-label">${esc(c.label)}</span>
      ${c.detail ? `<span class="check-detail">${esc(c.detail)}</span>` : ""}
    </li>`).join("");
}

function renderNow(s) {
  const v = s.view || {};
  const box = $("nowKey");
  const t = v.target;
  if (t === null || t === undefined) {
    box.textContent = "–"; box.className = "now-key";
    $("nowName").textContent = s.state === "running" ? "선수를 고르는 중" : "아직 없음";
    $("nowTags").innerHTML = "";
  } else {
    const p = v.players[t];
    box.textContent = v.target_key ?? "?";
    box.className = `now-key t${p.team}`;
    if (t !== lastTarget) { box.classList.add("bump"); setTimeout(() => box.classList.remove("bump"), 500); }
    $("nowName").textContent = `${p.team === 0 ? "왼쪽" : "오른쪽"} 팀 · 키 ${v.target_key}`;
    // 태그는 중요한 것 먼저, 최대 2개만
    const tags = (p.tags.length ? [...p.tags].sort((a, b) => HOT_TAGS.has(b) - HOT_TAGS.has(a)) : [v.phase === "buy" ? "구매 시간 둘러보기" : "기본"]).slice(0, 2);
    $("nowTags").innerHTML = tags.map((g) => `<span class="tag ${HOT_TAGS.has(g) ? "hot" : ""}">${esc(g)}</span>`).join("");
  }
  lastTarget = t;
  $("roundInfo").textContent = v.time !== undefined ? `${phaseText(v.phase)} · ${clock(v.time)}` : "";
}

function renderTeams(v) {
  const players = (v && v.players) || Array.from({ length: 10 }, (_, i) => ({
    slot: i, key: String((i + 1) % 10), team: i < 5 ? 0 : 1, alive: true, hp: null, score: null,
  }));
  $("aliveInfo").textContent = v && v.alive ? `${v.alive[0]} : ${v.alive[1]}` : "";
  for (const team of [0, 1]) {
    const el = $(`team${team}`);
    el.className = `team team-${team}`;
    el.innerHTML = players.filter((p) => p.team === team).map((p) => {
      const hp = p.hp === null || p.hp === undefined ? 0 : Math.round(p.hp * 100);
      const cls = ["player", p.alive ? "" : "dead", v && p.slot === v.target ? "target" : "",
                   v && p.slot === v.observed ? "observed" : ""].join(" ");
      return `<div class="${cls}" title="${esc((p.tags || []).join(", "))}">
        <div class="pk">${esc(p.key)}</div>
        <div class="hp"><i style="width:${p.alive ? hp : 0}%" class="${hp <= 30 ? "low" : ""}"></i></div>
      </div>`;
    }).join("");
  }
}

function renderFeed(items) {
  if (!items || !items.length) return;
  const ul = $("feed");
  const empty = ul.querySelector(".feed-empty");
  if (empty) empty.remove();
  for (const f of items) {
    if (f.id <= lastFeedId) continue;
    lastFeedId = f.id;
    const li = document.createElement("li");
    li.className = f.kind;
    li.textContent = f.text.replace(/^── | ──$/g, "");
    ul.prepend(li);  // 최신이 위
  }
  while (ul.children.length > 120) ul.lastChild.remove();
}

/* ---------------- 도우미 ---------------- */
function esc(s) { return String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]); }
function clock(t) { const m = Math.floor(t / 60), s = Math.floor(t % 60); return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`; }
function phaseText(p) { return { buy: "구매 단계", live: "라운드 진행", end: "라운드 종료" }[p] || ""; }

function applyTheme(theme) {
  if (theme === "light" || theme === "dark") document.documentElement.dataset.theme = theme;
  else delete document.documentElement.dataset.theme;
}

/* 키보드 이벤트 → 엔진이 아는 키 이름 */
function keyName(e) {
  const c = e.code;
  if (/^Key[A-Z]$/.test(c)) return c.slice(3).toLowerCase();
  if (/^F([1-9]|1[0-2])$/.test(c)) return c.toLowerCase();
  const map = { Space: "space", Tab: "tab", Insert: "insert", Delete: "delete", Home: "home", End: "end",
                PageUp: "pageup", PageDown: "pagedown", ShiftLeft: "shift", ControlLeft: "ctrl", AltLeft: "alt",
                ArrowLeft: "left", ArrowRight: "right", ArrowUp: "up", ArrowDown: "down" };
  return map[c] || null;
}

/* ---------------- 설정 ---------------- */
async function loadSettings() {
  const cfg = await api.get_settings();
  supportedKeys = cfg._keys || [];
  $("dryRun").checked = !!cfg.dry_run;
  $("autoLaunch").checked = cfg.auto_launch !== false;
  showFreecamKey(cfg.freecam_key);
  applyTheme(cfg.theme);
}

function showFreecamKey(k) {
  const b = $("freecamKeyBtn");
  b.textContent = k ? k.toUpperCase() : "등록 안 함";
  b.classList.toggle("set", !!k);
}

function captureKey() {
  const modal = $("keyModal");
  modal.hidden = false;
  const onKey = async (e) => {
    e.preventDefault();
    let k;
    if (e.key === "Escape") k = undefined;
    else if (e.key === "Backspace") k = "";
    else {
      k = keyName(e);
      if (k === null || ["f6", "f7", "f8", "f10"].includes(k) || (supportedKeys.length && !supportedKeys.includes(k))) {
        modal.querySelector("h3").textContent = "그 키는 쓸 수 없어요 — 다른 키를 눌러 주세요";
        return;
      }
    }
    window.removeEventListener("keydown", onKey, true);
    modal.hidden = true;
    modal.querySelector("h3").textContent = "프리캠 키 누르기";
    if (k !== undefined) { await api.set_setting("freecam_key", k); showFreecamKey(k); }
  };
  window.addEventListener("keydown", onKey, true);
}

/* ---------------- 연결 ---------------- */
function wire() {
  $("startBtn").onclick = () => (document.body.dataset.state === "idle" ? api.start() : api.stop());
  $("autoBtn").onclick = () => api.command("auto");
  $("freecamBtn").onclick = () => api.command("freecam");
  $("calBtn").onclick = () => api.command("calibrate");
  $("checksToggle").onclick = () => { checksCollapsed = !checksCollapsed; };
  $("feedMore").onclick = () => {
    const simple = $("feed").classList.toggle("simple");
    $("feedMore").textContent = simple ? "자세히" : "간단히";
  };
  $("freecamKeyBtn").onclick = captureKey;
  $("dryRun").onchange = (e) => api.set_setting("dry_run", e.target.checked);
  $("autoLaunch").onchange = (e) => api.set_setting("auto_launch", e.target.checked);
  $("logsBtn").onclick = () => api.open_logs();
  $("minBtn").onclick = () => api.minimize();
  $("closeBtn").onclick = () => api.close();
  $("themeBtn").onclick = async () => {
    const cur = document.documentElement.dataset.theme
      || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
    const next = cur === "dark" ? "light" : "dark";
    applyTheme(next);
    api.set_setting("theme", next);
  };
  $("reviewBtn").onclick = async () => {
    $("reviewBtn").disabled = true;
    const r = await api.make_review();
    if (!r.started) { $("reviewBtn").disabled = false; $("reviewStatus").textContent = r.message || ""; }
  };
}

async function poll() {
  try {
    render(await api.snapshot(lastFeedId));
    const rv = await api.review_status();
    if (rv.message) $("reviewStatus").textContent = rv.message;
    $("reviewBtn").disabled = rv.running;
  } catch (e) { console.error(e); }
  setTimeout(poll, 200);
}

async function boot(realApi) {
  api = realApi;
  wire();
  await loadSettings();
  poll();
}

if (new URLSearchParams(location.search).has("demo")) {
  boot(makeDemoApi());
} else {
  window.addEventListener("pywebviewready", () => boot(window.pywebview.api));
}

/* ---------------- 브라우저 미리보기용 가짜 엔진 ---------------- */
function makeDemoApi() {
  let state = "idle", t0 = 0, feedId = 0, auto = true, freecam = false;
  const cfg = { freecam_key: "", dry_run: false, auto_launch: true, theme: "system", _keys: [] };
  const feed = [];
  const lines = [
    ["phase", "── 라운드 시작 ──"], ["kill", "[01:05] 킬  왼쪽 키 3 → 오른쪽 키 6 (첫 킬)   생존 5 대 4"],
    ["info", "[01:05] 쓰러진 자리 근처 오른쪽 키 9 — 복수 기회"], ["camera", "[01:05]   ▶ 카메라 → 왼쪽 키 3  (대상 사망 → 교전, 킬(1), 첫 킬)"],
    ["spike", "[01:18] 오른쪽 키 7 스파이크 설치 시도 중"], ["info", "[01:31] 오른쪽 키 0 체력이 거의 없는 채로 교전 중"],
    ["big", "[01:49] 오른쪽 키 7 혼자 남았습니다 — 1 대 4 클러치 상황"],
  ];
  const checkSeq = ["monitor", "game", "window", "spectate", "layout", "minimap", "calibrate"];
  const labels = ["화면 크기", "발로란트 실행", "게임 창 모드", "리플레이·관전 화면", "화면 위치 맞추기", "미니맵 숫자 표시", "키 ↔ 선수 맞추기"];
  const details = ["1920 × 1080", "실행 중", "주 모니터 · 전체 창 모드", "관전 화면 확인", "크기 83% · 위치 (+160, +90)px 보정", "숫자가 보여요", "10명 모두 확인"];
  const snapshot = (since) => {
    const el = (Date.now() - t0) / 1000;
    let checks = checkSeq.map((id, i) => ({ id, label: labels[i], status: "pending", detail: "" }));
    if (state !== "idle") {
      const done = Math.min(7, Math.floor(el / 0.6));
      checks = checks.map((c, i) => (i < done ? { ...c, status: i === 2 ? "warn" : "ok", detail: i === 2 ? "창 모드예요. 전체 창 모드로 바꾸면 더 정확해요." : details[i] }
        : i === done ? { ...c, status: "running" } : c));
      if (done >= 7 && state === "checking") state = "running";
    }
    let view = {};
    if (state === "running") {
      const k = Math.floor(el * 0.6) % lines.length;
      while (feed.length < k + 1) feed.push({ id: ++feedId, kind: lines[feed.length][0], text: lines[feed.length][1] });
      const target = [2, 6, 7, 9][Math.floor(el / 3) % 4];
      view = {
        time: 60 + el, phase: "live", target, target_key: String((target + 1) % 10), observed: target, alive: [4, 3],
        reason: "점수 우위", players: Array.from({ length: 10 }, (_, i) => ({
          slot: i, key: String((i + 1) % 10), team: i < 5 ? 0 : 1, alive: ![1, 5, 8].includes(i),
          hp: [1, .2, .8, .55, 1, 0, .9, .35, 0, .25][i], score: [40, null, 95, 20, 60, null, 30, 120, null, 85][i],
          tags: i === target ? ["교전", "빈사", "수적 열세"] : [], kills: 0,
        })),
      };
    }
    return { state, message: state === "idle" ? "시작 버튼을 누르면 나머지는 알아서 할게요." : state === "checking" ? "점검 중이에요…" : "자동 관전 중이에요. F8 멈춤 · F6 프리캠 · F7 다시 맞추기",
             checks, auto, freecam, dry_run: cfg.dry_run, view, feed: feed.filter((f) => f.id > since) };
  };
  return {
    start: () => { state = "checking"; t0 = Date.now(); },
    stop: () => { state = "idle"; },
    command: (c) => { if (c === "auto") auto = !auto; if (c === "freecam") freecam = !freecam; },
    snapshot: async (since) => snapshot(since),
    get_settings: async () => cfg,
    set_setting: async (k, v) => { cfg[k] = v; },
    open_logs: () => {}, minimize: () => {}, close: () => {},
    make_review: async () => ({ started: false, message: "미리보기에서는 쓸 수 없어요." }),
    review_status: async () => ({ running: false, message: "" }),
  };
}
