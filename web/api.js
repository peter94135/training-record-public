"use strict";
const previewTheme = new URLSearchParams(location.search).get("preview-theme");
if (["light", "dark"].includes(previewTheme))
  document.documentElement.dataset.previewTheme = previewTheme;
const $ = (s, e = document) => e.querySelector(s);
const $$ = (s, e = document) => [...e.querySelectorAll(s)];
const TOKEN_KEY = "training.token",
  TAB_KEY = "training.tab",
  REST_KEY = "training.restEnd";
function store(key, value) {
  try {
    if (value === undefined) return localStorage.getItem(key);
    if (value === null) localStorage.removeItem(key);
    else localStorage.setItem(key, value);
  } catch {}
}
const esc = (s) =>
  String(s ?? "").replace(
    /[&<>"']/g,
    (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c],
  );
const num = (n) =>
  n == null ? "—" : Number(n).toLocaleString("zh-TW", { maximumFractionDigits: 1 });
const pad = (n) => String(n).padStart(2, "0");
const state = {
  tab: "records",
  meta: null,
  month: "",
  day: null,
  mode: "cal",
  period: "month",
  periodOffset: 0,
  dirty: false,
  workout: null,
  missing: null,
};
const todayISO = () =>
  state.meta?.today ||
  new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Taipei",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(new Date());
const color = (m) =>
  `var(--c${state.meta.muscles.indexOf(m) < 8 ? state.meta.muscles.indexOf(m) + 1 : "-rest"})`;
const duration = (n) =>
  n == null
    ? "—"
    : `${Math.floor(n / 3600) ? Math.floor(n / 3600) + " 小時 " : ""}${Math.floor((n % 3600) / 60)} 分`;
const setText = (s, ex) =>
  s.weight == null && s.reps == null
    ? "—"
    : `${s.weight == null ? "" : (ex.kind === "assisted" ? "−" : "") + num(s.weight) + " " + (s.unit || ex.default_unit) + " × "}${s.reps == null ? "—" : s.reps}`;
// 組號：暖身組標 W，正式組（含遞減、力竭）從 1 開始編號。
const setLabels = (sets) => {
  let n = 0;
  return sets.map((s) =>
    s.set_type === "warmup"
      ? { tag: "W", name: "暖身組" }
      : (n++, { tag: { drop: "D", failure: "F" }[s.set_type] || String(n), name: `第 ${n} 組` }),
  );
};
// 「上次」對齊：暖身組對上次的暖身組、正式組對上次的正式組，各自依序。
const lastSets = (we) => {
  const warm = we.last_sets.filter((x) => x.set_type === "warmup"),
    work = we.last_sets.filter((x) => x.set_type !== "warmup");
  let a = 0,
    b = 0;
  return we.sets.map((s) => (s.set_type === "warmup" ? warm[a++] : work[b++]));
};
// 加重提示：上次的正式組（不含暖身、遞減）都已完成、同重量同單位，且之後每組次數都不少於第一組，
// 表示這個重量做得完，下次可加一級（kg 用設定的級距，lb 用兩倍）；輔助動作改為提示減輕輔助。
const progressHint = (we, step = 2.5) => {
  const ex = we.exercise;
  if (ex.kind !== "weight_reps" && ex.kind !== "assisted") return null;
  const work = (we.last_sets || []).filter((x) => x.set_type !== "warmup" && x.set_type !== "drop");
  if (work.length < 2 || work.some((x) => !x.done || x.weight == null || x.reps == null)) return null;
  const { weight, reps } = work[0],
    unitOf = (x) => x.unit || ex.default_unit,
    unit = unitOf(work[0]);
  if (work.some((x) => x.weight !== weight || unitOf(x) !== unit || x.reps < reps)) return null;
  const head = `上次 ${work.length} 組${ex.kind === "assisted" ? "輔助" : ""} ${num(weight)} ${unit} 都做到 ${reps} 下`;
  if (ex.kind === "assisted") return weight > 0 ? `${head}，可以試著減輕輔助` : null;
  const next = Math.round((weight + (unit === "lb" ? step * 2 : step)) * 100) / 100;
  return `${head}，可以加到 ${next} ${unit}`;
};
// 部位輪替：近 6 週內出現至少兩次的訓練名稱視為固定部位，依各自最近一次的日期由舊到新排，
// 最久沒練的就是「今天輪到」；同一天以 id 較小（較早建立）的排前面。
const rotation = (rows, day = todayISO()) => {
  const since = new Date(Date.parse(day) - 42 * 864e5).toISOString().slice(0, 10),
    groups = new Map();
  for (const w of rows) {
    const name = (w.name || "").trim();
    if (!name || w.date < since || w.date > day) continue;
    const g = groups.get(name) || { name, count: 0, last: null };
    g.count++;
    if (!g.last || w.date > g.last.date || (w.date === g.last.date && w.id > g.last.id)) g.last = w;
    groups.set(name, g);
  }
  return [...groups.values()]
    .filter((g) => g.count >= 2)
    .map(({ name, last }) => ({ name, id: last.id, date: last.date, days: Math.round((Date.parse(day) - Date.parse(last.date)) / 864e5) }))
    .sort((a, b) => (a.date < b.date ? -1 : a.date > b.date ? 1 : a.id - b.id));
};
const shortDay = (day) => `${+day.slice(5, 7)}/${+day.slice(8, 10)}`;
const agoText = (days) => (days === 0 ? "今天" : `${days} 天前`);
let toastTimer,
  renderVersion = 0;
function toast(text) {
  $("#toast").textContent = text;
  $("#toast").hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => ($("#toast").hidden = true), 4000);
}
async function api(path, { method = "GET", body, form } = {}) {
  const headers = {};
  if (store(TOKEN_KEY)) headers.Authorization = "Bearer " + store(TOKEN_KEY);
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const r = await fetch("/api" + path, {
    method,
    headers,
    body: form || (body === undefined ? undefined : JSON.stringify(body)),
  });
  const data = r.headers.get("content-type")?.includes("json") ? await r.json() : null;
  if (!r.ok) {
    if (r.status === 401 && path != "/login") showLogin();
    throw new Error(
      typeof data?.detail === "string"
        ? data.detail
        : Array.isArray(data?.detail)
          ? data.detail.map((x) => x.msg).join("、")
          : "連線失敗，請重試",
    );
  }
  return data;
}
const run =
  (f) =>
  (...a) => {
    try {
      return Promise.resolve(f(...a)).catch((e) => toast(e.message));
    } catch (e) {
      toast(e.message);
    }
  };
function showLogin() {
  $("#app").hidden = true;
  $("#login").hidden = false;
}
