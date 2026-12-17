"use strict";
function workoutCards(rows) {
  if (!rows.length) return empty("這個期間沒有訓練紀錄");
  const days = [...new Set(rows.map((w) => w.date))];
  return days
    .map(
      (day) =>
        `<div class="day-group"><div class="day-head"><span>${dayLabel(day)}</span><span>${day}</span></div><div class="rec-list">${rows
          .filter((w) => w.date === day)
          .map(
            (w) =>
              `<button class="rec" data-workout="${w.id}"><span class="rec-title">${esc(w.name)}</span><span class="rec-amt">${num(w.volume)} <small>kg</small></span><span class="rec-sub"><span class="inline-dots">${w.muscles.map((m) => `<i class="dot" style="background:${color(m)}" title="${esc(m)}"></i>`).join("")}</span>${w.exercise_count} 動作・${w.set_count} 組・${duration(w.duration_seconds)}</span></button>`,
          )
          .join("")}</div></div>`,
    )
    .join("");
}
function bindWorkouts() {
  $$("[data-workout]").forEach((b) => (b.onclick = run(() => showWorkout(+b.dataset.workout))));
}
async function loadRecords() {
  const view = ++renderVersion;
  const rows = await api("/workouts?month=" + state.month);
  if (view !== renderVersion) return;
  screen(
    "紀錄",
    /* HTML */ `
      <div class="segmented" role="group" aria-label="紀錄顯示方式">
        <button
          data-mode="cal"
          class="${state.mode === "cal" ? "on" : ""}"
          aria-pressed="${state.mode === "cal"}"
        >
          月曆
        </button>
        <button
          data-mode="list"
          class="${state.mode === "list" ? "on" : ""}"
          aria-pressed="${state.mode === "list"}"
        >
          清單
        </button>
      </div>
      <div class="month-nav">
        <button class="nav-btn" id="prev-month" aria-label="上個月">‹</button>
        <button
          class="month-label month-pick"
          id="list-month"
          aria-haspopup="dialog"
          aria-expanded="false"
        >
          ${state.month.replace("-", " 年 ")} 月
          <svg viewBox="0 0 24 24" aria-hidden="true">
            <path d="m7 10 5 5 5-5" />
          </svg>
        </button>
        <button class="nav-btn" id="next-month" aria-label="下個月">›</button>
      </div>
      <div id="calendar" ${state.mode === "list" ? "hidden" : ""}></div>
      <div class="totals">
        <span>
          本月
          <b>${rows.length}</b>
          次
        </span>
        <span>
          <b>${rows.reduce((n, w) => n + w.set_count, 0)}</b>
          組
        </span>
        <span>
          容量
          <b>${num(rows.reduce((n, w) => n + w.volume, 0))}</b>
          kg
        </span>
      </div>
      <div id="record-list"></div>
    `,
  );
  topAction("補登", openBackdate);
  const shift = (d) => {
    const [y, m] = state.month.split("-").map(Number);
    const n = new Date(y, m - 1 + d, 1);
    state.month = `${n.getFullYear()}-${pad(n.getMonth() + 1)}`;
    state.day = null;
    return loadRecords();
  };
  $("#prev-month").onclick = run(() => shift(-1));
  $("#next-month").onclick = run(() => shift(1));
  $("#list-month").onclick = () => {
    const [y, m] = state.month.split("-").map(Number);
    openPicker({
      btn: $("#list-month"),
      y,
      m,
      onDone: (y, m) => {
        state.month = `${y}-${pad(m)}`;
        state.day = null;
        run(loadRecords)();
      },
      onToday: () => {
        state.month = todayISO().slice(0, 7);
        state.day = todayISO();
        run(loadRecords)();
      },
    });
  };
  $$("[data-mode]").forEach(
    (b) =>
      (b.onclick = run(() => {
        state.mode = b.dataset.mode;
        return loadRecords();
      })),
  );
  const list = () => {
    $("#record-list").innerHTML = workoutCards(
      state.mode === "cal" && state.day ? rows.filter((w) => w.date === state.day) : rows,
    );
    bindWorkouts();
  };
  if (state.mode === "cal") {
    const [y, m] = state.month.split("-").map(Number),
      days = new Date(y, m, 0).getDate(),
      offset = new Date(y, m - 1, 1).getDay();
    $("#calendar").innerHTML = /* HTML */ `
      <div class="cal">
        ${[..."日一二三四五六"]
          .map((d) => `<div class="cal-wd">${d}</div>`)
          .join("")}${"<div></div>".repeat(offset)}${Array.from({ length: days }, (_, i) => {
          const day = state.month + "-" + pad(i + 1),
            ms = [...new Set(rows.filter((w) => w.date === day).flatMap((w) => w.muscles))];
          return /* HTML */ `
            <button
              class="cal-day ${day === todayISO() ? "today" : ""} ${day === state.day ? "sel" : ""}"
              data-day="${day}"
            >
              <span class="d">${i + 1}</span>
              <span class="dots">
                ${ms.map((g) => `<i class="dot" style="background:${color(g)}"></i>`).join("")}
              </span>
            </button>
          `;
        }).join("")}
      </div>
    `;
    $$("[data-day]").forEach(
      (b) =>
        (b.onclick = () => {
          state.day = state.day === b.dataset.day ? null : b.dataset.day;
          $$("[data-day]").forEach((x) => x.classList.toggle("sel", x.dataset.day === state.day));
          list();
        }),
    );
  }
  list();
}
async function showWorkout(id) {
  const view = ++renderVersion;
  const w = await api("/workouts/" + id);
  if (view !== renderVersion) return;
  state.workout = w;
  screen(
    w.name,
    /* HTML */ `
      <p class="period-caption">${w.date}・${dayLabel(w.date)}</p>
      <div class="detail-summary">
        <span>
          <b>${w.set_count}</b>
          組
        </span>
        <span><b>${duration(w.duration_seconds)}</b></span>
        <span>
          <b>${num(w.volume)}</b>
          kg
        </span>
      </div>
      ${w.note
        ? /* HTML */ `
            <p class="note">${esc(w.note)}</p>
          `
        : ""}${w.exercises
        .map(
          (we) =>
            `<section class="card"><div class="row between"><h2>${esc(we.exercise.name)}</h2>${
              we.missing
                ? /* HTML */ `
                    <button
                      class="text-btn small-link"
                      data-missing="${we.exercise_id}"
                      data-block="${we.id}"
                    >
                      補填 ${we.missing}
                    </button>
                  `
                : ""
            }</div>${
              we.note
                ? /* HTML */ `
                    <p class="note">${esc(we.note)}</p>
                  `
                : ""
            }${we.sets.map((s, i, all) => `<div class="set-line"><span class="muted">${s.set_type === "warmup" ? "" : setLabels(all)[i].tag} <small>${{ normal: "", warmup: "暖身", drop: "遞減", failure: "力竭" }[s.set_type]}</small></span><span class="num">${setText(s, we.exercise)}</span></div>`).join("")}</section>`,
        )
        .join("")}
      <div id="workout-actions"></div>
    `,
  );
  back(
    () => navigate(state.tab),
    { records: "紀錄", training: "訓練", exercises: "動作" }[state.tab] || "紀錄",
  );
  bindMissing();
  if (typeof workoutActions === "function") workoutActions(w);
}
async function loadExercises() {
  const view = ++renderVersion;
  const rows = await api("/exercises");
  if (view !== renderVersion) return;
  screen(
    "動作",
    /* HTML */ `
      <div class="filters">
        <input id="exercise-search" type="search" placeholder="搜尋動作" aria-label="搜尋動作" />
        <select id="exercise-muscle" aria-label="篩選肌群">
          <option value="">全部肌群</option>
          ${state.meta.muscles.map((m) => `<option>${m}</option>`).join("")}
        </select>
      </div>
      <div id="exercise-count" class="totals"></div>
      <div id="exercise-list" class="grouped-list"></div>
    `,
  );
  topAction("新增", () => editExercise());
  const render = () => {
    const filtered = rows.filter(
      (e) =>
        !e.archived &&
        e.name.includes($("#exercise-search").value) &&
        (!$("#exercise-muscle").value || e.muscle_group === $("#exercise-muscle").value),
    );
    $("#exercise-count").textContent = `${filtered.length} 個動作`;
    $("#exercise-list").innerHTML =
      state.meta.muscles
        .map((m) => {
          const es = filtered.filter((e) => e.muscle_group === m);
          return es.length
            ? /* HTML */ `
                <section>
                  <div class="section-head group-label">
                    <h2>
                      <i class="swatch" style="background:${color(m)}"></i>
                      ${m}
                    </h2>
                    <span>${es.length}</span>
                  </div>
                  <div class="rec-list">
                    ${es
                      .map(
                        (e) =>
                          `<button class="rec exercise-rec" data-exercise="${e.id}"><span class="rec-title">${esc(e.name)}</span><span class="rec-tail">${
                            e.missing
                              ? /* HTML */ `
                                  <span class="tag badge">待補 ${e.missing}</span>
                                `
                              : ""
                          }${chevron}</span><span class="rec-sub">${e.workout_count} 次訓練・${e.last_date ? e.last_date + " 最近一次" : "尚未記錄"}</span></button>`,
                      )
                      .join("")}
                  </div>
                </section>
              `
            : "";
        })
        .join("") || empty("沒有符合的動作");
    $$("[data-exercise]").forEach(
      (b) => (b.onclick = run(() => showExercise(+b.dataset.exercise))),
    );
  };
  $("#exercise-search").oninput = render;
  $("#exercise-muscle").onchange = render;
  render();
}
const picker = $("#month-picker");
const wheelYears = [];
let pickerCfg = null; // {btn, y, m, yearOnly, onDone(y, m), onToday()}

function wheelRow(col) {
  return parseFloat(getComputedStyle(col).getPropertyValue("--row")) || 40;
}
function wheelIndex(col) {
  return Math.max(0, Math.min(col.children.length - 1, Math.round(col.scrollTop / wheelRow(col))));
}
function wheelMark(col) {
  const i = wheelIndex(col);
  [...col.children].forEach((el, j) => {
    el.classList.toggle("on", j === i);
    el.setAttribute("aria-selected", String(j === i));
  });
}
function wheelTo(col, i, smooth) {
  col.scrollTo({ top: i * wheelRow(col), behavior: smooth ? "smooth" : "auto" });
  if (!smooth) wheelMark(col);
}
function fillWheels(cur) {
  const t = new Date(todayISO() + "T00:00:00");
  const lo = Math.min(t.getFullYear() - 10, cur),
    hi = Math.max(t.getFullYear() + 5, cur);
  wheelYears.length = 0;
  for (let y = lo; y <= hi; y++) wheelYears.push(y);
  $("#wheel-y").innerHTML = wheelYears
    .map(
      (y) => /* HTML */ `
        <div role="option">${y} 年</div>
      `,
    )
    .join("");
  $("#wheel-m").innerHTML = Array.from(
    { length: 12 },
    (_, i) => /* HTML */ `
      <div role="option">${i + 1} 月</div>
    `,
  ).join("");
}
function openPicker(cfg) {
  pickerCfg = cfg;
  fillWheels(cfg.y);
  $("#wheel-m").hidden = !!cfg.yearOnly;
  picker.showModal();
  cfg.btn.setAttribute("aria-expanded", "true");
  requestAnimationFrame(() => {
    // 對話框顯示後才量得到高度
    wheelTo($("#wheel-y"), wheelYears.indexOf(cfg.y));
    if (!cfg.yearOnly) wheelTo($("#wheel-m"), (cfg.m || 1) - 1);
  });
}
function closePicker() {
  if (picker.open) picker.close();
  pickerCfg?.btn.setAttribute("aria-expanded", "false");
}
picker.addEventListener("close", () => pickerCfg?.btn.setAttribute("aria-expanded", "false"));
$$(".wheel").forEach((col) => {
  let timer;
  col.addEventListener(
    "scroll",
    () => {
      clearTimeout(timer);
      timer = setTimeout(() => wheelMark(col), 60);
    },
    { passive: true },
  );
  col.addEventListener("click", (e) => {
    // 點某一列就捲到那裡
    const i = [...col.children].indexOf(e.target.closest(".wheel > div"));
    if (i >= 0) wheelTo(col, i, true);
  });
  col.addEventListener("keydown", (e) => {
    const d = { ArrowUp: -1, ArrowDown: 1 }[e.key];
    if (!d) return;
    e.preventDefault();
    wheelTo(col, Math.max(0, Math.min(col.children.length - 1, wheelIndex(col) + d)), true);
  });
});
$("#mp-cancel").addEventListener("click", closePicker);
$("#mp-done").addEventListener("click", () => {
  const cfg = pickerCfg;
  const y = wheelYears[wheelIndex($("#wheel-y"))];
  const m = cfg.yearOnly ? null : wheelIndex($("#wheel-m")) + 1;
  closePicker();
  cfg.onDone(y, m);
});
$("#mp-today").addEventListener("click", () => {
  const cfg = pickerCfg;
  closePicker();
  cfg.onToday();
});
picker.addEventListener("click", (e) => {
  if (e.target === picker) closePicker();
}); // 點灰色背景關掉
