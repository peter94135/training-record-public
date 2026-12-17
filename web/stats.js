"use strict";
const prNames = {
  max_weight: "最大重量",
  max_e1rm: "估計 1RM",
  max_set_volume: "單組最大容量",
  max_workout_volume: "單次最大容量",
  min_assistance: "最小輔助",
  reps_at_assistance: "同輔助最多次數",
};
// 輔助重量（後端存 kg）依動作單位顯示，器材是 lb 就看 lb；其他 PR 都是公斤。
const assistText = (kg, unit) => `${num(toUnit(Number(kg), unit))} ${unit}`;
function prText(type, value, unit = "kg", assistanceKg = null) {
  if (type === "reps_at_assistance") return `−${assistText(assistanceKg, unit)} × ${value} 次`;
  if (type === "min_assistance") return assistText(value, unit);
  return `${num(value)} kg`;
}
function prCards(pr, unit = "kg") {
  return /* HTML */ `
    <section class="card">
      <h2>個人紀錄</h2>
      <dl class="pr-list">
        ${Object.entries(pr)
          .map(
            ([key, value]) =>
              `<div><dt>${prNames[key]}</dt><dd>${
                key === "reps_at_assistance"
                  ? Object.entries(value)
                      .map(([w, r]) => `−${assistText(w, unit)} × ${r}`)
                      .join("、") || "—"
                  : value == null
                    ? "—"
                    : key === "min_assistance"
                      ? assistText(value, unit)
                      : `${num(value)} <small>kg</small>`
              }</dd></div>`,
          )
          .join("")}
      </dl>
    </section>
  `;
}
const toUnit = (kg, unit) => (kg == null ? null : unit === "lb" ? kg / 0.45359237 : kg);
const axisNum = (n) => (n >= 10000 ? num(n / 10000) + "萬" : num(n));
function chart(
  rows,
  key,
  title,
  { line = false, invert = false, embedded = false, axis = (label) => label.slice(5) } = {},
) {
  const valid = rows.filter((r) => r[key] != null);
  if (!valid.length)
    return /* HTML */ `
      <section class="card">
        <h2>${title}</h2>
        ${empty("還沒有可計算的資料")}
      </section>
    `;
  const width = 360,
    height = 160,
    padX = 44,
    padY = 22,
    min = line ? Math.min(...valid.map((r) => r[key])) : 0,
    max = Math.max(...valid.map((r) => r[key])),
    range = max - min || 1;
  const x = (i) => padX + ((i + 0.5) * (width - padX - 10)) / rows.length,
    y = (v) => padY + (invert ? (v - min) / range : 1 - (v - min) / range) * (height - 2 * padY);
  let marks = rows
    .map((r, i) =>
      r[key] == null
        ? ""
        : line
          ? /* HTML */ `
              <circle cx="${x(i)}" cy="${y(r[key])}" r="3" />
            `
          : /* HTML */ `
              <rect
                class="bar"
                x="${x(i) - ((width - padX - 10) / rows.length) * 0.32}"
                y="${y(r[key])}"
                width="${Math.max(1, ((width - padX - 10) / rows.length) * 0.64)}"
                height="${height - padY - y(r[key])}"
                rx="2"
              />
            `,
    )
    .join("");
  if (line)
    marks =
      /* HTML */ `<path class="plot" d="${rows.map((r, i) => (r[key] == null ? "" : `${i === 0 || rows[i - 1][key] == null ? "M" : "L"} ${x(i)} ${y(r[key])}`)).join(" ")}"/>` +
      marks;
  return /* HTML */ `
    <section class="${embedded ? "embedded-chart" : "card"} chart-card">
      <h2>${title}</h2>
      <svg class="chart" viewBox="0 0 ${width} ${height}" role="img" aria-label="${esc(title)}">
        <path class="axis" d="M${padX} ${padY}V${height - padY}H${width}" />
        <text x="0" y="${padY + 5}">${axisNum(invert ? min : max)}</text>
        <text x="0" y="${height - padY}">${axisNum(invert ? max : min)}</text>
        ${marks}
        <text class="date-label" x="${padX}" y="${height - 2}">${esc(axis(rows[0].label))}</text>
        <text class="date-label" text-anchor="end" x="${width - 10}" y="${height - 2}">
          ${esc(axis(rows[rows.length - 1].label))}
        </text>
        ${rows
          .map(
            (r, i) =>
              `<rect class="hit" tabindex="0" role="button" aria-label="${esc(r.label)}：${num(r[key])}" data-tip="${esc(r.label)}：${num(r[key])}" x="${x(i) - (width - padX - 10) / rows.length / 2}" y="0" width="${(width - padX - 10) / rows.length}" height="${height}"><title>${esc(r.label)}：${num(r[key])}</title></rect>`,
          )
          .join("")}
      </svg>
      <p class="chart-tip" aria-live="polite"></p>
      <details class="table-view">
        <summary>數據清單</summary>
        <div class="chart-list">
          ${rows
            .map((r) => `<div><span>${esc(r.label)}</span><span>${num(r[key])}</span></div>`)
            .join("")}
        </div>
      </details>
    </section>
  `;
}
function bindCharts() {
  $$("[data-tip]").forEach((el) =>
    ["pointerenter", "click", "focus"].forEach((ev) =>
      el.addEventListener(ev, () => {
        const card = el.closest(".chart-card");
        if (card) $(".chart-tip", card).textContent = el.dataset.tip;
      }),
    ),
  );
}
async function showExercise(id, metric = "max_weight") {
  const view = ++renderVersion;
  const data = await api("/exercises/" + id + "/history"),
    ex = data.exercise;
  if (view !== renderVersion) return;
  const noBW = ex.kind === "assisted" && data.history.every((h) => h.bodyweight == null),
    key = noBW && metric === "max_weight" ? "min_assistance" : metric;
  screen(
    ex.name,
    /* HTML */ `
      <div class="row between">
        <span class="small muted">${ex.muscle_group} · ${ex.equipment}</span>
        <button class="text-btn" id="edit-exercise">編輯動作</button>
      </div>
      ${prCards(data.pr, ex.default_unit)}${ex.kind === "assisted"
        ? /* HTML */ `
            <p class="small muted">
              ${noBW
                ? "尚無體重紀錄，請到設定記錄體重。圖表顯示輔助重量，往上代表輔助變少。"
                : "輔助重量越少越強；有效負重＝當時體重 − 輔助重量。"}
            </p>
          `
        : ""}
      <div class="segmented">
        ${[
          ["max_weight", ex.kind === "assisted" ? "有效負重" : "最大重量"],
          ["max_e1rm", "估計 1RM"],
          ["volume", "容量"],
        ]
          .map(
            ([k, t]) =>
              `<button data-metric="${k}" class="${metric === k ? "on" : ""}">${t}</button>`,
          )
          .join("")}
      </div>
      ${chart(
        [...data.history].reverse().map((h) => ({
          ...h,
          label: h.date,
          min_assistance: toUnit(h.min_assistance, ex.default_unit),
        })),
        key,
        noBW && key === "min_assistance"
          ? `輔助重量（${ex.default_unit}，反向）`
          : metric === "volume"
            ? "訓練容量（kg）"
            : metric === "max_e1rm"
              ? "估計 1RM（kg）"
              : ex.kind === "assisted"
                ? "有效負重（kg）"
                : "最大重量（kg）",
        { line: true, invert: noBW && key === "min_assistance" },
      )}
      <div class="row between">
        <h2>訓練歷史</h2>
        <button class="text-btn" data-missing="${id}">補填缺漏</button>
      </div>
      <div class="rec-list history-list">
        ${data.history
          .map(
            (h) =>
              `<button class="list-item" data-workout="${h.workout_id}"><div class="row between"><strong>${h.date}</strong><span class="muted small">${esc(h.name)}</span></div><p class="small">${h.sets.map((s) => setText(s, ex)).join(" / ")}</p><p class="note">${esc(h.note)}</p></button>`,
          )
          .join("") || empty("尚無訓練紀錄")}
      </div>
    `,
  );
  back(loadExercises, "動作庫");
  bindWorkouts();
  bindCharts();
  bindMissing();
  $$("[data-metric]").forEach((b) => (b.onclick = run(() => showExercise(id, b.dataset.metric))));
  $("#edit-exercise").onclick = run(() => editExercise(ex));
}
const periodNames = { month: "月", quarter: "季", year: "年", all: "全部" };
// 日曆期間：offset 0 是本月／本季／今年，-1 是上一個，依此類推。
function periodRange(kind, offset) {
  const [y, m] = todayISO().split("-").map(Number),
    size = { month: 1, quarter: 3, year: 12 }[kind],
    index = Math.floor((y * 12 + m - 1) / size) + offset,
    first = index * size,
    year = Math.floor(first / 12),
    month = (first % 12) + 1,
    last = new Date(Date.UTC(year, month - 1 + size, 0)).toISOString().slice(0, 10),
    start = `${year}-${pad(month)}-01`;
  const title =
    kind === "year"
      ? `${year} 年`
      : kind === "quarter"
        ? `${year} 年 第 ${(month + 2) / 3} 季`
        : `${year} 年 ${month} 月`;
  return { start, end: last, title };
}
const mondayOf = (iso) => {
  const d = new Date(iso + "T12:00:00Z");
  d.setUTCDate(d.getUTCDate() - ((d.getUTCDay() + 6) % 7));
  return d.toISOString().slice(0, 10);
};
// 「全部」會跨年，月份標籤要帶年份。
const bucketLabel = (iso, by, all) =>
  by === "week" ? iso : all ? iso.slice(0, 7) : `${+iso.slice(5, 7)} 月`;
async function loadStats() {
  const view = ++renderVersion;
  if (!periodNames[state.period]) state.period = "month";
  const today = todayISO(),
    all = state.period === "all";
  let first = null;
  if (all) {
    // 全部：從第一筆完成的訓練開始，依月份分桶。
    first = (await api("/stats/summary?to=" + today)).first_date;
    if (view !== renderVersion) return;
  }
  const range = all ? null : periodRange(state.period, state.periodOffset || 0),
    start = all ? first || today : range.start,
    end = all || range.end > today ? today : range.end,
    by = all || state.period === "year" ? "month" : "week",
    unitName = by === "month" ? "月" : "週",
    query = "?from=" + start + "&to=" + end;
  let [sum, buckets, weekly, muscles, goals, exercises] = await Promise.all([
    api("/stats/summary" + query),
    api("/stats/weekly" + query + "&by=" + by),
    // 肌群目標以完整一週計算，期間頭尾跨期的週也算整週。
    api("/stats/weekly?from=" + mondayOf(start) + "&to=" + end),
    api("/stats/muscles" + query),
    api("/stats/goals"),
    api("/exercises"),
  ]);
  if (view !== renderVersion) return;
  buckets = buckets.map((w) => ({ ...w, label: bucketLabel(w.week, by, all) }));
  screen(
    "分析",
    /* HTML */ `
      <div class="segmented" aria-label="統計期間">
        ${Object.entries(periodNames)
          .map(
            ([v, t]) =>
              `<button class="${state.period === v ? "on" : ""}" data-period="${v}" aria-pressed="${state.period === v}">${t}</button>`,
          )
          .join("")}
      </div>
      <div class="month-nav period-nav">
        ${all
          ? `<span class="month-label">全部紀錄</span>`
          : `<button class="nav-btn" id="prev-period" aria-label="上一${periodNames[state.period]}">‹</button>
        <span class="month-label">${range.title}</span>
        <button class="nav-btn" id="next-period" aria-label="下一${periodNames[state.period]}" ${(state.periodOffset || 0) >= 0 ? "disabled" : ""}>›</button>`}
      </div>
      <p class="period-caption">${start} ～ ${end}</p>
      <section class="card summary-card">
        <dl class="summary-grid">
          ${[
            ["訓練次數", sum.workouts, "次"],
            // 百萬以上改用「萬 kg」，手機兩欄放得下。
            sum.volume >= 1e6
              ? ["總容量", num(sum.volume / 1e4), "萬 kg"]
              : ["總容量", num(sum.volume), "kg"],
            [
              "總時長",
              Math.floor(sum.duration_seconds / 3600) +
                ":" +
                pad(Math.floor((sum.duration_seconds % 3600) / 60)),
              "小時 : 分",
            ],
            ["連續訓練", sum.streak_weeks, "週"],
          ]
            .map(
              ([label, n, unit]) =>
                `<div><dt>${label}</dt><dd>${n}<small>${unit}</small></dd></div>`,
            )
            .join("")}
        </dl>
      </section>
      <section class="card trend-panel">
        <div class="subtabs" aria-label="每${unitName}指標">
          ${[
            ["workouts", "次數"],
            ["volume", "容量"],
            ["minutes", "時長"],
          ]
            .map(
              ([key, label]) =>
                `<button data-weekly="${key}" class="${(state.statsMetric || "workouts") === key ? "on" : ""}">${label}</button>`,
            )
            .join("")}
        </div>
        <div id="weekly-chart"></div>
      </section>
      <section class="card chart-card">
        <div class="card-head">
          <h2>肌群組數</h2>
          <span class="small muted">共 ${sum.sets} 組</span>
        </div>
        <div class="share-bar">
          ${muscles
            .filter((m) => m.sets)
            .map(
              (m) =>
                `<button style="background:${color(m.muscle_group)};flex:${m.sets}" data-tip="${m.muscle_group}：${m.sets} 組" aria-label="${m.muscle_group} ${m.sets} 組" title="${m.muscle_group} ${m.sets} 組"></button>`,
            )
            .join("")}
        </div>
        <p class="chart-tip" aria-live="polite"></p>
        <div class="share-list">
          <div class="share-head">
            <span>肌群</span>
            <span>組數</span>
            <span>容量 kg</span>
            <span>占比</span>
          </div>
          ${[...muscles]
            .sort((a, b) => b.sets - a.sets)
            .filter((m) => m.sets)
            .map(
              (m) =>
                `<div class="share-row"><span class="name"><i class="swatch" style="background:${color(m.muscle_group)}"></i>${m.muscle_group}</span><span class="num">${m.sets}</span><span class="num">${num(m.volume)}</span><span class="muted num">${sum.sets ? Math.round((m.sets / sum.sets) * 100) : 0}%</span></div>`,
            )
            .join("") || empty("沒有訓練紀錄")}
        </div>
      </section>
      <section class="card">
        <div class="card-head">
          <h2>每週肌群目標</h2>
          <button class="text-btn" id="edit-goals">設定目標</button>
        </div>
        <label class="field">
          訓練週
          <select id="goal-week">
            ${[...weekly]
              .reverse()
              .map((w) => `<option>${w.week}</option>`)
              .join("")}
          </select>
        </label>
        <div id="goal-rows"></div>
      </section>
      <section class="card">
        <h2>動作趨勢</h2>
        <label class="field">
          動作
          <select id="trend-exercise">
            ${exercises
              .filter((e) => ["weight_reps", "assisted"].includes(e.kind))
              .map((e) => `<option value="${e.id}">${esc(e.name)}</option>`)
              .join("")}
          </select>
        </label>
        <div id="exercise-trend"></div>
      </section>
      ${combinedChart(buckets, unitName, by)}
    `,
  );
  const renderWeekly = () => {
    const key = state.statsMetric || "workouts",
      titles = {
        workouts: `每${unitName}訓練次數`,
        volume: `每${unitName}容量（kg）`,
        minutes: `每${unitName}時長（分）`,
      };
    $("#weekly-chart").innerHTML = buckets.length
      ? chart(
          buckets.map((w) => ({ ...w, minutes: w.duration_seconds / 60 })),
          key,
          titles[key],
          { embedded: true, axis: by === "month" ? (label) => label : undefined },
        )
      : empty("這段期間沒有資料");
    $$("[data-weekly]").forEach((b) => {
      b.classList.toggle("on", b.dataset.weekly === key);
      b.setAttribute("aria-pressed", String(b.dataset.weekly === key));
    });
    bindCharts();
  };
  $$("[data-weekly]").forEach(
    (b) =>
      (b.onclick = () => {
        state.statsMetric = b.dataset.weekly;
        renderWeekly();
      }),
  );
  renderWeekly();
  $$("[data-period]").forEach(
    (b) =>
      (b.onclick = run(() => {
        state.period = b.dataset.period;
        state.periodOffset = 0;
        return loadStats();
      })),
  );
  const step = (delta) =>
    run(() => {
      state.periodOffset = Math.min(0, (state.periodOffset || 0) + delta);
      return loadStats();
    });
  if (!all) {
    $("#prev-period").onclick = step(-1);
    $("#next-period").onclick = step(1);
  }
  bindCharts();
  const drawGoals = () => {
    const week = weekly.find((w) => w.week === $("#goal-week").value);
    $("#goal-rows").innerHTML = state.meta.muscles
      .map((m) => {
        const done = week?.muscle_sets[m] || 0,
          goal = goals[m];
        return /* HTML */ `
          <div class="goal-row">
            <span>${m}</span>
            <span>${done} 組</span>
            <span>
              ${goal ? (done >= goal ? "已達標" : "還差 " + (goal - done) + " 組") : "未設目標"}
            </span>
          </div>
        `;
      })
      .join("");
  };
  $("#goal-week").onchange = drawGoals;
  drawGoals();
  $("#edit-goals").onclick = () =>
    editGoals(goals, async (updated) => {
      goals = updated;
      drawGoals();
    });
  const choose = $("#trend-exercise");
  const trendable = exercises.filter((e) => ["weight_reps", "assisted"].includes(e.kind));
  // 預設選最近做過的動作（同一天取做過次數較多者），避免一打開就是沒有資料的動作。
  const recent = trendable
    .filter((e) => e.last_date)
    .sort((a, b) => b.last_date.localeCompare(a.last_date) || b.workout_count - a.workout_count)[0];
  if (trendable.some((e) => e.id === state.trendExercise)) choose.value = state.trendExercise;
  else if (recent) choose.value = recent.id;
  const drawTrend = async () => {
    const id = choose.value;
    if (!id) {
      $("#exercise-trend").innerHTML = empty("尚無可分析的動作");
      return;
    }
    state.trendExercise = Number(id);
    const { exercise, history } = await api("/exercises/" + id + "/history");
    if (view !== renderVersion || choose.value !== id) return;
    const assisted = exercise.kind === "assisted";
    // 輔助重量依動作預設單位顯示（器材是 lb 就看 lb）；後端一律存 kg。
    const unit = assisted ? exercise.default_unit || "kg" : "kg";
    const rows = history
      .filter((h) => h.date >= start && h.date <= end)
      .reverse()
      .map((h) => ({ ...h, label: h.date, assist: toUnit(h.min_assistance, unit) }));
    $("#exercise-trend").innerHTML = chart(
      rows,
      assisted ? "assist" : "max_e1rm",
      assisted ? `最低輔助重量（${unit}）` : "估計 1RM（kg）",
      { line: true, embedded: true },
    );
    bindCharts();
  };
  choose.onchange = run(drawTrend);
  await drawTrend();
}

function editGoals(goals, onSave) {
  modal(
    "每週目標組數",
    /* HTML */ `
      <form class="stack" id="goal-form">
        <p class="small muted">只計已完成的正式組。留白可清除目標。</p>
        <div class="grid2">
          ${state.meta.muscles
            .map(
              (m) =>
                `<label class="field">${m}<input name="${m}" type="number" min="1" max="999" inputmode="numeric" value="${goals[m] || ""}"></label>`,
            )
            .join("")}
        </div>
        <button class="btn-primary">儲存目標</button>
      </form>
    `,
  );
  $("#goal-form").onsubmit = run(async (event) => {
    event.preventDefault();
    const goals = Object.fromEntries(
      [...new FormData(event.target)].filter(([, v]) => v !== "").map(([m, v]) => [m, Number(v)]),
    );
    const saved = await api("/stats/goals", { method: "PUT", body: goals });
    $("#sheet").close();
    await onSave(saved);
  });
}

function combinedChart(weeks, unitName = "週", by = "week") {
  const measured = weeks.map((w) => w.bodyweight).filter((v) => v != null);
  if (!measured.length && !weeks.some((w) => w.volume)) return empty("這段期間沒有體重與訓練量紀錄");
  const maxVolume = Math.max(1, ...weeks.map((w) => w.volume));
  const low = Math.floor(Math.min(...measured)),
    high = Math.max(low + 1, Math.ceil(Math.max(...measured)));
  const step = 260 / weeks.length,
    x = (i) => 50 + (i + 0.5) * step,
    base = 130,
    top = 22;
  const volumeY = (v) => base - ((base - top) * v) / maxVolume;
  const weightY = (v) => base - ((base - top) * (v - low)) / (high - low);
  const bars = weeks
    .map(
      (w, i) =>
        `<rect class="bar" x="${x(i) - step * 0.33}" y="${volumeY(w.volume)}" width="${step * 0.66}" height="${base - volumeY(w.volume)}"/>`,
    )
    .join("");
  const points = weeks.flatMap((w, i) =>
    w.bodyweight == null ? [] : [{ x: x(i), y: weightY(w.bodyweight), i }],
  );
  const path = points
    .map((p, i) => `${i && points[i - 1].i === p.i - 1 ? "L" : "M"} ${p.x} ${p.y}`)
    .join(" ");
  return /* HTML */ `
    <section class="card chart-card">
      <h2>體重與訓練容量</h2>
      <p class="small muted">柱 · 每${unitName}總容量（左軸 kg）　線 · 每${unitName}平均體重（右軸 kg）</p>
      <svg class="chart combined" viewBox="0 0 360 152" role="img" aria-label="每${unitName}體重與容量">
        <path class="axis" d="M50 22V130H310V22" fill="none" />
        <text x="2" y="26">${axisNum(maxVolume)}</text>
        <text x="32" y="130">0</text>
        ${points.length
          ? /* HTML */ `
              <text x="316" y="26">${high}</text>
              <text x="316" y="130">${low}</text>
            `
          : ""}
        ${bars}
        <path class="weight-line" d="${path}" />
        ${points
          .map((p) => `<circle class="weight-point" cx="${p.x}" cy="${p.y}" r="3"/>`)
          .join("")}
        <text x="50" y="148">${by === "month" ? weeks[0].label : weeks[0].week.slice(5)}</text>
        <text x="310" y="148" text-anchor="end">${by === "month" ? weeks.at(-1).label : weeks.at(-1).week.slice(5)}</text>
      </svg>
      <details class="table-view">
        <summary>每${unitName}數據</summary>
        ${weeks
          .map(
            (w) =>
              `<div class="goal-row"><span>${w.label}</span><span>${num(w.volume)} kg</span><span>${num(w.bodyweight)} kg</span></div>`,
          )
          .join("")}
      </details>
    </section>
  `;
}
