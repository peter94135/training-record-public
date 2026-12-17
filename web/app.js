"use strict";
$("#login-form").onsubmit = async (e) => {
  e.preventDefault();
  try {
    const r = await api("/login", { method: "POST", body: { password: $("#password").value } });
    store(TOKEN_KEY, r.token);
    $("#password").value = "";
    await start();
  } catch (err) {
    $("#login-error").textContent = err.message;
  }
};
function screen(title, html, keepScroll = false) {
  const y = scrollY;
  $("#page-title").textContent = title;
  $("#main").innerHTML = '<div class="tab page-content">' + html + "</div>";
  $("#top-action").hidden = true;
  $("#nav-back").hidden = true;
  $("#main").dataset.page = state.tab;
  // 同一個畫面重畫（加組、刪組、移動動作）維持原本的捲動位置；換頁才回到頂端。
  if (keepScroll) {
    if (lockedScroll === null) window.scrollTo(0, y);
  } else {
    if (lockedScroll !== null) lockedScroll = 0;
    window.scrollTo(0, 0);
  }
}
function topAction(label, action) {
  const b = $("#top-action");
  b.hidden = false;
  b.textContent = label;
  b.onclick = run(action);
}
const chevron = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m9 5 7 7-7 7"/></svg>';
const dayLabel = (day) =>
  new Date(day + "T12:00:00+08:00").toLocaleDateString("zh-TW", {
    timeZone: "Asia/Taipei",
    month: "numeric",
    day: "numeric",
    weekday: "short",
  });
const empty = (t) => /* HTML */ `
  <div class="empty">${esc(t)}</div>
`;
const back = (fn, label = "返回") => {
  const b = $("#nav-back");
  b.hidden = false;
  b.setAttribute("aria-label", "返回" + label);
  b.onclick = run(fn);
};
function modal(title, html, { centered = false } = {}) {
  $("#sheet").classList.toggle("centered", centered);
  $("#sheet-title").textContent = title;
  $("#sheet-body").innerHTML = html;
  if (!$("#sheet").open) $("#sheet").showModal();
}
$("#sheet-close").onclick = () => $("#sheet").close();
$("#sheet").addEventListener("click", (e) => {
  if (e.target === $("#sheet")) $("#sheet").close();
});
// 數字欄（重量、次數）點下去時游標一律放到最右邊，改數字從尾端刪；iOS 會在 focus 後才擺游標，所以延到下一幀。
const caretToEnd = (e) => {
  const el = e.target;
  if (!el.matches?.('input[inputmode="decimal"], input[inputmode="numeric"]') || el.type !== "text") return;
  requestAnimationFrame(() => el.setSelectionRange(el.value.length, el.value.length));
};
document.addEventListener("focusin", caretToEnd);
document.addEventListener("click", caretToEnd);
let lockedScroll = null;
const watchDialogs = new MutationObserver(() => {
  const open = $$("dialog").some((d) => d.open);
  if (open && lockedScroll === null) {
    lockedScroll = scrollY;
    Object.assign(document.body.style, {
      position: "fixed",
      top: `-${lockedScroll}px`,
      left: "0",
      right: "0",
    });
  } else if (!open && lockedScroll !== null) {
    const y = lockedScroll;
    lockedScroll = null;
    Object.assign(document.body.style, { position: "", top: "", left: "", right: "" });
    scrollTo(0, y);
  }
});
$$("dialog").forEach((d) =>
  watchDialogs.observe(d, { attributes: true, attributeFilter: ["open"] }),
);
async function navigate(tab) {
  await flushAll();
  if (state.dirty && !confirm("還有未儲存的輸入，確定離開？")) return;
  state.dirty = false;
  state.tab = tab;
  store(TAB_KEY, tab);
  $$(".tabbar button").forEach((b) => b.classList.toggle("active", b.dataset.tab === tab));
  await (
    {
      records: loadRecords,
      exercises: loadExercises,
      training: loadTraining,
      stats: loadStats,
      settings: loadSettings,
      missing: () => loadMissing(),
    }[tab] || loadRecords
  )();
}
$$(".tabbar button").forEach((b) => (b.onclick = run(() => navigate(b.dataset.tab))));
window.addEventListener("beforeunload", (e) => {
  if (state.dirty) {
    e.preventDefault();
    e.returnValue = "";
  }
});
function bindMissing() {
  $$("[data-missing]").forEach(
    (b) => (b.onclick = run(() => loadMissing(+b.dataset.missing, +b.dataset.block || null))),
  );
}
async function start() {
  [state.meta, state.settings] = await Promise.all([api("/meta"), api("/settings")]);
  state.month = state.month || todayISO().slice(0, 7);
  $("#login").hidden = true;
  $("#app").hidden = false;
  await navigate(location.hash === "#missing" ? "missing" : store(TAB_KEY) || "training");
}
if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});

if (store(TOKEN_KEY)) run(start)();
