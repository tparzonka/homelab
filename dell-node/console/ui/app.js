// Konsola: lockscreen + ekran główny sterowane padem (Gamepad API).
// Stan (idle/home/playing) trzyma console-session (/api/state); UI tylko go wyświetla.
"use strict";

const $ = (id) => document.getElementById(id);
const ICONS = {
  luna: '<svg viewBox="0 0 24 24"><path d="M12 3l9 16H3z"/><path d="M8.5 15h7"/></svg>',
  steamlink: '<svg viewBox="0 0 24 24"><rect x="3" y="4" width="18" height="12" rx="2"/><path d="M8 20h8M12 16v4"/><path d="M10 8.5l4 1.5-4 1.5z"/></svg>',
  default: '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="8"/><path d="M10 9l5 3-5 3z"/></svg>',
};
// Miejsca bloku zegara na ekranie czuwania (left, bottom) — zmiana co kilka minut chroni TV przed wypaleniem.
// Blok ma ~52vh wysokości i ~48vw szerokości: bottom ≤ 40vh, left ≤ 44vw, żeby nie wyjść poza ekran.
const STANDBY_SPOTS = [["6vw", "16vh"], ["30vw", "38vh"], ["10vw", "34vh"], ["40vw", "10vh"], ["20vw", "24vh"]];
const STANDBY_EVERY = 4 * 60 * 1000;

const FOCUS_WEIGHT = 1.7;    // ile razy szerszy jest wybrany panel od pozostałych

let services = [];
let focus = 0;
let zone = "doors";          // gdzie jest fokus: "doors" (panele usług) albo "status" (przycisk w pasku stanu)
let state = { state: "idle" };
let launching = null;        // id usługi w trakcie uruchamiania
let toastTimer = null;

// --- dźwięki (< 100 ms, niskie częstotliwości) ---
let ac = null;
function blip(freq, ms, vol = 0.12, type = "sine") {
  try {
    ac = ac || new AudioContext();
    const o = ac.createOscillator(), g = ac.createGain(), t = ac.currentTime;
    o.type = type; o.frequency.value = freq;
    g.gain.setValueAtTime(vol, t);
    g.gain.exponentialRampToValueAtTime(0.0001, t + ms / 1000);
    o.connect(g).connect(ac.destination); o.start(t); o.stop(t + ms / 1000);
  } catch (e) { /* brak audio nie może blokować UI */ }
}
const sfx = {
  move: () => blip(190, 45, 0.10, "triangle"),
  confirm: () => { blip(240, 70, 0.14); setTimeout(() => blip(320, 60, 0.10), 40); },
  wake: () => blip(150, 90, 0.10),
};

// --- zegar ---
const fmtTime = new Intl.DateTimeFormat("pl-PL", { hour: "2-digit", minute: "2-digit" });
const fmtDate = new Intl.DateTimeFormat("pl-PL", { weekday: "long", day: "numeric", month: "long" });
function tickClock() {
  const now = new Date();
  $("lock-time").textContent = fmtTime.format(now);
  $("st-time").textContent = fmtTime.format(now);
  const d = fmtDate.format(now);
  $("lock-date").textContent = d.charAt(0).toUpperCase() + d.slice(1);
}

// --- pogoda (kody WMO z Open-Meteo) ---
const WMO = [
  [[0], "Bezchmurnie", "sun"], [[1], "Prawie bezchmurnie", "sun-cloud"], [[2], "Częściowe zachmurzenie", "sun-cloud"],
  [[3], "Pochmurno", "cloud"], [[45, 48], "Mgła", "fog"], [[51, 53, 55, 56, 57], "Mżawka", "rain"],
  [[61, 63, 65, 66, 67, 80, 81, 82], "Deszcz", "rain"], [[71, 73, 75, 77, 85, 86], "Śnieg", "snow"], [[95, 96, 99], "Burza", "storm"],
];
const W_SVG = {
  sun: '<circle cx="12" cy="12" r="4.5"/><path d="M12 2v2M12 20v2M2 12h2M20 12h2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
  moon: '<path d="M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5z"/>',
  "sun-cloud": '<path d="M9 4v1.5M4 9h1.5M5.5 5.5l1 1"/><circle cx="10" cy="9.5" r="3"/><path d="M8 19h9a3.5 3.5 0 0 0 0-7 5 5 0 0 0-9.6 1.5A3 3 0 0 0 8 19z"/>',
  cloud: '<path d="M7 18h10a4 4 0 0 0 0-8 6 6 0 0 0-11.5 2A3 3 0 0 0 7 18z"/>',
  fog: '<path d="M4 10h16M3 14h18M6 18h12"/>',
  rain: '<path d="M7 14h10a4 4 0 0 0 0-8 6 6 0 0 0-11.5 2A3 3 0 0 0 7 14z"/><path d="M9 17l-1 3M13 17l-1 3M17 17l-1 3"/>',
  snow: '<path d="M7 14h10a4 4 0 0 0 0-8 6 6 0 0 0-11.5 2A3 3 0 0 0 7 14z"/><path d="M9 18h.01M13 20h.01M16 18h.01"/>',
  storm: '<path d="M7 14h10a4 4 0 0 0 0-8 6 6 0 0 0-11.5 2A3 3 0 0 0 7 14z"/><path d="M12 14l-2 4h3l-2 4"/>',
};
async function loadWeather() {
  try {
    const w = await (await fetch("/api/weather")).json();
    if (w.temp === undefined) return;
    let [, desc, icon] = WMO.find(([codes]) => codes.includes(w.code)) || [null, "", "cloud"];
    if (icon === "sun" && !w.is_day) icon = "moon";
    $("w-icon").innerHTML = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">${W_SVG[icon]}</svg>`;
    $("w-temp").textContent = w.temp; $("w-desc").textContent = desc; $("w-city").textContent = w.city;
    $("w-feels").textContent = w.feels; $("w-max").textContent = w.max; $("w-min").textContent = w.min;
    $("weather").hidden = false;
  } catch (e) { /* pogoda opcjonalna */ }
}

// --- ekran czuwania: przenoszenie bloku zegara ---
let spot = 0;
function moveStandby() {
  if (document.body.dataset.view !== "lock") return;
  const el = $("standby");
  el.classList.add("moving");
  setTimeout(() => {
    spot = (spot + 1) % STANDBY_SPOTS.length;
    el.style.setProperty("--sx", STANDBY_SPOTS[spot][0]);
    el.style.setProperty("--sy", STANDBY_SPOTS[spot][1]);
    el.classList.remove("moving");
  }, 1300);
}

// --- drzwi (panele usług) ---
async function logoSvg(s) {
  if (!s.logo) return ICONS[s.id] || ICONS.default;
  try { return await (await fetch(s.logo)).text(); } catch (e) { return ICONS.default; }
}
async function renderTiles() {
  const logos = await Promise.all(services.map(logoSvg));
  $("tiles").innerHTML = services.map((s, i) => {
    const [bg1, bg2] = s.bg || ["#222", "#111"];
    return `
    <article class="door" data-i="${i}" style="--bg1:${bg1};--bg2:${bg2};--accent:${s.accent}">
      <span class="edge"></span>
      <div class="door-inner">
        <div class="mark">${logos[i]}</div>
        <h2>${s.name}</h2>
        <p>${s.subtitle}</p>
        <div class="go"><span class="glyph">✕</span>Uruchom</div>
      </div>
    </article>`;
  }).join("");
  applyFocus();
}
// Pasy ekranu dla drzwi: wybrane dostają FOCUS_WEIGHT, reszta po 1. Wynik w vw trafia do --l / --w (clip-path w CSS).
function layoutDoors() {
  const total = FOCUS_WEIGHT + services.length - 1;
  let left = 0;
  document.querySelectorAll(".door").forEach((d, i) => {
    const w = 100 * (i === focus ? FOCUS_WEIGHT : 1) / total;
    d.style.setProperty("--l", `${left}vw`);
    d.style.setProperty("--w", `${w}vw`);
    left += w;
  });
}
function applyFocus() {
  document.querySelectorAll(".door").forEach((t, i) => t.classList.toggle("focus", i === focus));
  layoutDoors();
  const s = services[focus];
  if (s) document.documentElement.style.setProperty("--accent", s.accent);
}
function setZone(z, quiet = false) {
  if (zone === z) return;
  zone = z;
  document.body.dataset.zone = z;
  $("st-gameoff").classList.toggle("focus", z === "status");
  $("legend").innerHTML = z === "status"
    ? "<b>✕</b> wyłącza tryb gry i wznawia pobieranie. Krzyżak w dół wraca do gier."
    : "Przytrzymaj <b>PS</b> w grze, żeby wrócić tutaj";
  if (!quiet) sfx.move();
}
function move(dir) {
  if (!services.length) return;
  focus = (focus + dir + services.length) % services.length;   // pętla w poziomie
  sfx.move(); applyFocus();
}
function press(el) { el.classList.add("press"); setTimeout(() => el.classList.remove("press"), 140); }
function showToast(text) {
  const t = $("toast");
  t.textContent = text;
  t.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { t.hidden = true; }, 4000);
}
// Ręczne wyłączenie trybu gry: konsola przechodzi w spoczynek, game-mode wznawia torrenty.
async function gameModeOff() {
  sfx.confirm(); press($("st-gameoff"));
  try {
    const r = await fetch("/api/standby", { method: "POST" });
    if (!r.ok) throw new Error(r.status);
    setZone("doors", true);
    showToast("Tryb gry wyłączony. Pobieranie wróci za kilka sekund.");
    pollState();
  } catch (e) {
    showToast("Nie udało się wyłączyć trybu gry. Spróbuj jeszcze raz.");
  }
}
async function launch() {
  const s = services[focus];
  if (!s || launching) return;
  sfx.confirm();
  press(document.querySelector(`.door[data-i="${focus}"]`));
  launching = s.id;
  $("overlay-txt").textContent = `Uruchamiam ${s.name}`;
  $("overlay-note").textContent = s.launch_note || "";
  $("overlay").hidden = false;
  try {
    const r = await fetch(`/api/launch/${s.id}`, { method: "POST" });
    if (!r.ok) throw new Error(r.status);
  } catch (e) {
    $("overlay-txt").textContent = `${s.name} się nie uruchomił. Spróbuj jeszcze raz.`;
    setTimeout(() => { $("overlay").hidden = true; launching = null; }, 2500);
  }
}

// --- stan z demona ---
async function pollState() {
  try {
    const st = await (await fetch("/api/state")).json();
    if (!services.length && st.services) { services = st.services; renderTiles(); }
    const prev = state.state;
    state = st;
    const view = st.state === "idle" ? "lock" : "home";
    if (document.body.dataset.view !== view) {
      document.body.dataset.view = view;
      if (view === "lock") { focus = 0; setZone("doors", true); applyFocus(); } else { applyFocus(); }
    }
    if (st.state === "home" && prev === "playing") { $("overlay").hidden = true; launching = null; }
    if (st.state !== "playing" && !launching) $("overlay").hidden = true;
    if (st.state === "playing" && !launching) {      // np. po odświeżeniu strony w trakcie gry
      $("overlay-txt").textContent = "W grze"; $("overlay").hidden = false;
    }
    // pasek stanu
    $("st-net").classList.toggle("off", !st.net.ethernet);
    $("st-net-txt").textContent = st.net.ethernet ? "Ethernet" : "Brak sieci";
    const b = st.pad.battery;
    $("st-pad-txt").textContent = !st.pad.present ? "Brak pada" : b ? `${b.level}%` : "Pad";
    $("st-pad-chg").hidden = !(st.pad.present && b && b.charging);
  } catch (e) { /* demon chwilowo niedostępny */ }
}

// --- pad (Gamepad API) ---
const prevButtons = {};
let lastMove = 0;
function pollPad() {
  for (const gp of navigator.getGamepads()) {
    if (!gp) continue;
    const prev = prevButtons[gp.index] || [];
    const pressed = gp.buttons.map((b) => b.pressed);
    const justPressed = (i) => pressed[i] && !prev[i];
    const anyNew = pressed.some((p, i) => p && !prev[i]);
    prevButtons[gp.index] = pressed;

    const view = document.body.dataset.view;
    if (view === "lock" && anyNew) { sfx.wake(); fetch("/api/wake", { method: "POST" }); continue; }
    if (view !== "home" || state.state !== "home" || launching) continue;   // w grze UI ignoruje pada

    // przyciski w układzie „standard”: 0 ✕, 1 ○, 12–15 krzyżak (góra, dół, lewo, prawo)
    const now = performance.now(), x = gp.axes[0] || 0, y = gp.axes[1] || 0;
    const stick = (cond) => cond && now - lastMove > 350 && (lastMove = now);
    const up = justPressed(12) || stick(y < -0.6), down = justPressed(13) || stick(y > 0.6);
    const right = justPressed(15) || stick(x > 0.6), left = justPressed(14) || stick(x < -0.6);
    if (zone === "doors") {
      if (up) setZone("status");
      else if (right) move(1);
      else if (left) move(-1);
      if (justPressed(0)) launch();
    } else {
      if (down || justPressed(1)) setZone("doors");
      else if (justPressed(0)) gameModeOff();
    }
  }
  requestAnimationFrame(pollPad);
}

// klawiatura (diagnostyka)
addEventListener("keydown", (e) => {
  if (document.body.dataset.view === "lock") { fetch("/api/wake", { method: "POST" }); return; }
  if (zone === "doors") {
    if (e.key === "ArrowUp") setZone("status");
    if (e.key === "ArrowRight") move(1);
    if (e.key === "ArrowLeft") move(-1);
    if (e.key === "Enter") launch();
  } else {
    if (e.key === "ArrowDown" || e.key === "Escape") setZone("doors");
    if (e.key === "Enter") gameModeOff();
  }
});

document.body.dataset.zone = zone;
setInterval(moveStandby, STANDBY_EVERY);
tickClock(); setInterval(tickClock, 1000);
loadWeather(); setInterval(loadWeather, 10 * 60 * 1000);
pollState(); setInterval(pollState, 1000);
requestAnimationFrame(pollPad);
