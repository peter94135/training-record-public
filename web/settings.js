"use strict";
async function routineCards() {
  const rows = await api("/routines");
  return /* HTML */ `
    <section>
      <div class="section-head">
        <h2>訓練範本</h2>
        <button class="text-btn" id="new-routine">新增</button>
      </div>
      <div class="rec-list">
        ${rows
          .map(
            (r) =>
              `<div class="routine-rec"><div class="card-head"><strong>${esc(r.name)}</strong><button class="text-btn" data-routine-edit="${r.id}">編輯</button></div><p class="rec-sub">${r.exercises.length} 個動作・${r.exercises.reduce((n, e) => n + e.target_sets, 0)} 組</p><p class="routine-preview">${r.exercises.map((e) => esc(e.exercise.name)).join("、") || "尚未加入動作"}</p><button class="btn-ghost routine-start" data-routine-start="${r.id}">使用範本開始</button></div>`,
          )
          .join("") || '<p class="empty small">尚無範本，可從訓練紀錄建立。</p>'}
      </div>
    </section>
  `;
}
function bindRoutines() {
  $('[id="new-routine"]')?.addEventListener(
    "click",
    run(() => editRoutine()),
  );
  $$("[data-routine-start]").forEach(
    (b) => (b.onclick = run(() => beginWorkout({ routine_id: +b.dataset.routineStart }))),
  );
  $$("[data-routine-edit]").forEach(
    (b) => (b.onclick = run(() => editRoutine(+b.dataset.routineEdit))),
  );
}
async function saveRoutine(id) {
  const r = await api("/routines/from-workout/" + id, { method: "POST" });
  toast("已存成範本：" + r.name);
  await editRoutine(r.id);
}
async function editRoutine(id = null) {
  const [routines, exercises] = await Promise.all([api("/routines"), api("/exercises")]);
  const r = routines.find((r) => r.id === id);
  let items = (r?.exercises || []).map((e) => ({ ...e }));
  modal(
    r ? "編輯範本" : "新增範本",
    /* HTML */ `
      <form id="routine-form" class="stack">
        <label class="field">
          範本名稱
          <input name="name" required value="${esc(r?.name)}" />
        </label>
        <label class="field">
          備註
          <textarea name="note">${esc(r?.note)}</textarea>
        </label>
        <div id="routine-items" class="stack"></div>
        <div class="row">
          <select id="routine-pick" aria-label="新增範本動作">
            ${exercises
              .filter((e) => !e.archived)
              .map((e) => `<option value="${e.id}">${esc(e.name)}</option>`)
              .join("")}
          </select>
          <button type="button" class="btn-ghost" id="routine-add">加動作</button>
        </div>
        <button class="btn-primary">儲存範本</button>
      </form>
      ${r ? '<button class="text-btn danger-ghost" id="routine-delete">刪除範本</button>' : ""}
    `,
  );
  const render = () => {
    $("#routine-items").innerHTML = items
      .map(
        (e, i) =>
          `<div class="routine-item stack"><div class="row between"><strong class="small">${i + 1}. ${esc(exercises.find((x) => x.id === e.exercise_id)?.name)}</strong><span><button type="button" class="text-btn" data-r-up="${i}" aria-label="往前移">↑</button><button type="button" class="text-btn" data-r-remove="${i}">移除</button></span></div><div class="grid2"><label class="field">組數<input type="number" min="1" max="100" data-r-sets="${i}" value="${e.target_sets}" required></label><label class="field">預計次數<input type="number" min="0" data-r-reps="${i}" value="${e.target_reps ?? ""}"></label></div></div>`,
      )
      .join("");
    $$("[data-r-sets]").forEach(
      (el) => (el.oninput = () => (items[+el.dataset.rSets].target_sets = Number(el.value))),
    );
    $$("[data-r-reps]").forEach(
      (el) =>
        (el.oninput = () =>
          (items[+el.dataset.rReps].target_reps = el.value === "" ? null : Number(el.value))),
    );
    $$("[data-r-remove]").forEach(
      (el) =>
        (el.onclick = () => {
          items.splice(+el.dataset.rRemove, 1);
          render();
        }),
    );
    $$("[data-r-up]").forEach(
      (el) =>
        (el.onclick = () => {
          const i = +el.dataset.rUp;
          if (i > 0) [items[i - 1], items[i]] = [items[i], items[i - 1]];
          render();
        }),
    );
  };
  render();
  $("#routine-add").onclick = () => {
    if (!$("#routine-pick").value) {
      toast("請先新增動作");
      return;
    }
    items.push({
      exercise_id: +$("#routine-pick").value,
      target_sets: 3,
      target_reps: null,
      note: "",
    });
    render();
  };
  $("#routine-form").onsubmit = run(async (e) => {
    e.preventDefault();
    await api("/routines" + (id ? "/" + id : ""), {
      method: id ? "PATCH" : "POST",
      body: {
        name: e.target.elements.name.value,
        note: e.target.elements.note.value,
        exercises: items.map((x) => ({
          exercise_id: x.exercise_id,
          target_sets: x.target_sets,
          target_reps: x.target_reps,
          note: x.note || "",
        })),
      },
    });
    $("#sheet").close();
    toast("範本已儲存");
    if (state.tab === "settings") await loadSettings();
    else await loadTraining();
  });
  if (r)
    $("#routine-delete").onclick = run(async () => {
      if (!confirm("刪除此範本？歷史訓練會保留。")) return;
      await api("/routines/" + id, { method: "DELETE" });
      $("#sheet").close();
      await navigate(state.tab);
    });
}
async function mergeExercise(ex) {
  const rows = (await api("/exercises")).filter((e) => e.id !== ex.id && e.kind === ex.kind);
  modal(
    "合併動作",
    /* HTML */ `
      <p class="small muted">
        將「${esc(ex.name)}」的歷史與範本移到所選動作，並使用目標動作的設定。
      </p>
      <select id="merge-target" aria-label="合併目標">
        ${rows.map((e) => `<option value="${e.id}">${esc(e.name)}</option>`).join("")}
      </select>
      <button class="btn-primary" id="confirm-merge" ${rows.length ? "" : "disabled"}>合併</button>
    `,
  );
  $("#confirm-merge").onclick = run(async () => {
    if (!confirm("確認合併？此操作無法自動復原。")) return;
    const id = +$("#merge-target").value;
    await api("/exercises/" + ex.id + "/merge", { method: "POST", body: { into_id: id } });
    $("#sheet").close();
    await showExercise(id);
  });
}
async function loadSettings() {
  const view = ++renderVersion;
  const [settings, missing, weights, routines] = await Promise.all([
    api("/settings"),
    api("/sets/missing"),
    api("/bodyweight"),
    api("/routines"),
  ]);
  if (view !== renderVersion) return;
  state.settings = settings;
  const latest = weights[weights.length - 1];
  const item = (id, title, caption, value) =>
    `<button class="setting-row" id="${id}"><span><strong>${title}</strong>${caption ? `<small>${caption}</small>` : ""}</span><span class="setting-tail">${value || ""}${chevron}</span></button>`;
  screen(
    "設定",
    /* HTML */ `
      <section>
        <div class="section-head"><h2>訓練</h2></div>
        <div class="rec-list">
          ${item(
            "edit-preferences",
            "訓練偏好",
            "單位、休息時間與重量級距",
            settings.default_unit + " / " + settings.rest_seconds + " 秒",
          )}${item(
            "push-preference",
            "鎖定畫面休息提醒",
            "此裝置的通知",
            store(PUSH_ENABLED) ? "已開啟" : "未開啟",
          )}${item("manage-routines", "訓練範本", "管理常用課表", routines.length + " 個")}${item(
            "manage-bodyweight",
            "體重紀錄",
            latest ? "最近記錄 " + latest.date : "記錄體重變化",
            latest ? num(latest.weight_kg) + " kg" : "尚未記錄",
          )}${item("sync-health", "同步健康資料", "從 HealthAll 匯入每日體重", "")}${item(
            "open-missing",
            "補填缺漏紀錄",
            "補齊缺少重量或次數的組",
            missing.remaining
              ? /* HTML */ `
                  <span class="tag badge">${missing.remaining} 組</span>
                `
              : "已完整",
          )}
        </div>
      </section>
      <section class="card">
        <h2>資料</h2>
        <p class="muted small">匯入 FitFit 紀錄，或將目前資料匯出保存。</p>
        <div class="grid2">
          <button class="btn-ghost" id="open-import">匯入 CSV</button>
          <button class="btn-ghost" id="export-csv">匯出 CSV</button>
        </div>
        <button class="btn-ghost" id="export-backup">下載完整備份</button>
        <p class="small muted">完整備份包含訓練、範本、體重與設定。</p>
      </section>
      <button class="btn-ghost danger-ghost" id="logout">登出</button>
    `,
  );
  $("#push-preference").onclick = run(togglePush);
  $("#edit-preferences").onclick = () => preferencesEditor(settings);
  $("#manage-routines").onclick = run(loadRoutineSettings);
  $("#manage-bodyweight").onclick = run(loadBodyweightSettings);
  $("#sync-health").onclick = run(healthSync);
  $("#open-missing").onclick = run(() => loadMissing());
  $("#open-import").onclick = importEditor;
  $("#export-csv").onclick = run(() => download("/export/csv", "training-record.csv"));
  $("#export-backup").onclick = run(() => download("/export/backup", "training-backup.db"));
  $("#logout").onclick = run(async () => {
    await flushAll();
    await stopRest();
    store(TOKEN_KEY, null);
    state.workout = null;
    showLogin();
  });
}
function preferencesEditor(settings) {
  modal(
    "訓練偏好",
    /* HTML */ `
      <form id="settings-form" class="stack">
        <div class="grid2">
          <label class="field">
            預設單位
            <select name="default_unit">
              <option ${settings.default_unit === "kg" ? "selected" : ""}>kg</option>
              <option ${settings.default_unit === "lb" ? "selected" : ""}>lb</option>
            </select>
          </label>
          <label class="field">
            休息秒數
            <input
              type="number"
              name="rest_seconds"
              min="0"
              max="3600"
              value="${settings.rest_seconds}"
              required
            />
          </label>
        </div>
        <label class="field">
          重量級距
          <input
            type="number"
            name="weight_step"
            min="0.01"
            max="100"
            step="0.01"
            value="${settings.weight_step}"
            required
          />
        </label>
        <button class="btn-primary">儲存偏好</button>
      </form>
    `,
  );
  $("#settings-form").onsubmit = run(async (e) => {
    e.preventDefault();
    const f = e.target.elements;
    state.settings = await api("/settings", {
      method: "PATCH",
      body: {
        default_unit: f.default_unit.value,
        rest_seconds: Number(f.rest_seconds.value),
        weight_step: Number(f.weight_step.value),
      },
    });
    $("#sheet").close();
    toast("偏好已儲存");
    await loadSettings();
  });
}
async function loadRoutineSettings() {
  const view = ++renderVersion,
    html = await routineCards();
  if (view !== renderVersion) return;
  screen("範本管理", html);
  back(loadSettings, "設定");
  bindRoutines();
}
// 先預覽 HealthAll 會新增或改動哪些體重，確認後才寫入；同天已有的紀錄會被健康資料取代。
async function healthSync() {
  const plan = await api("/bodyweight/sync"),
    { add, update, latest } = plan;
  if (!add.length && !update.length) {
    toast(latest ? `體重已是最新（HealthAll 最新到 ${latest}）` : "HealthAll 沒有體重資料");
    return;
  }
  const kg = (n) => `${num(n)} kg`;
  modal(
    "同步健康資料",
    /* HTML */ `
      <div class="stack">
        <p class="small muted">HealthAll 最新資料到 ${latest}。每天取第一筆。</p>
        ${add.length
          ? /* HTML */ `
              <h3>新增 ${add.length} 筆</h3>
              <div class="chart-list">
                ${add
                  .map((r) => `<div><span>${r.date}</span><span>${kg(r.weight_kg)}</span></div>`)
                  .join("")}
              </div>
            `
          : ""}
        ${update.length
          ? /* HTML */ `
              <h3>取代 ${update.length} 筆已有紀錄</h3>
              <div class="chart-list">
                ${update
                  .map(
                    (r) =>
                      `<div><span>${r.date}${r.old_note ? "" : "（手動）"}</span><span>${kg(r.old_weight_kg)} → ${kg(r.weight_kg)}</span></div>`,
                  )
                  .join("")}
              </div>
            `
          : ""}
        <button class="btn-primary" id="confirm-health-sync">同步</button>
      </div>
    `,
  );
  $("#confirm-health-sync").onclick = run(async () => {
    const done = await api("/bodyweight/sync", { method: "POST" });
    $("#sheet").close();
    toast(`已同步體重：新增 ${done.added} 筆、取代 ${done.updated} 筆`);
    await loadSettings();
  });
}
async function loadBodyweightSettings() {
  const view = ++renderVersion,
    rows = await api("/bodyweight");
  if (view !== renderVersion) return;
  screen(
    "體重紀錄",
    /* HTML */ `
      <p class="small muted">點選紀錄可修改體重與備註。</p>
      <div class="rec-list">
        ${[...rows]
          .reverse()
          .map(
            (w) =>
              `<button class="rec" data-bw-edit="${w.id}"><span class="rec-title">${w.date}</span><span class="rec-amt">${num(w.weight_kg)} <small>kg</small></span>${
                w.note
                  ? /* HTML */ `
                      <span class="rec-sub">${esc(w.note)}</span>
                    `
                  : ""
              }</button>`,
          )
          .join("") || empty("尚無體重紀錄")}
      </div>
    `,
  );
  back(loadSettings, "設定");
  topAction("新增", () => bodyweightEditor());
  $$("[data-bw-edit]").forEach(
    (b) => (b.onclick = () => bodyweightEditor(rows.find((w) => w.id === +b.dataset.bwEdit))),
  );
}
function bodyweightEditor(w = null) {
  modal(
    w ? "編輯體重" : "新增體重",
    /* HTML */ `
      <form id="bodyweight-form" class="stack">
        <div class="grid2">
          <label class="field">
            日期
            <input
              type="date"
              name="date"
              value="${w?.date || todayISO()}"
              max="${todayISO()}"
              ${w ? "readonly" : ""}
              required
            />
          </label>
          <label class="field">
            體重（kg）
            <input
              type="number"
              name="weight_kg"
              inputmode="decimal"
              step="0.1"
              min="1"
              max="1000"
              value="${w?.weight_kg ?? ""}"
              required
            />
          </label>
        </div>
        <label class="field">
          備註
          <input name="note" value="${esc(w?.note)}" />
        </label>
        <button class="btn-primary">儲存體重</button>
      </form>
      ${w
        ? '<button class="text-btn danger-ghost" id="delete-bodyweight">刪除此筆紀錄</button>'
        : ""}
    `,
  );
  $("#bodyweight-form").onsubmit = run(async (e) => {
    e.preventDefault();
    const body = Object.fromEntries(new FormData(e.target));
    body.weight_kg = Number(body.weight_kg);
    await api("/bodyweight", { method: "POST", body });
    $("#sheet").close();
    toast("體重已儲存");
    await loadBodyweightSettings();
  });
  if (w)
    $("#delete-bodyweight").onclick = run(async () => {
      if (!confirm("刪除此筆體重紀錄？")) return;
      await api("/bodyweight/" + w.id, { method: "DELETE" });
      $("#sheet").close();
      await loadBodyweightSettings();
    });
}
function importEditor() {
  modal(
    "匯入 FitFit CSV",
    /* HTML */ `
      <form id="import-form" class="stack">
        <p class="muted small">選擇 FitFit 匯出的 CSV 檔案。相同來源紀錄會自動略過。</p>
        <label class="field">
          CSV 檔案
          <input id="csv-file" type="file" accept=".csv,text/csv" required />
        </label>
        <button class="btn-primary">匯入紀錄</button>
      </form>
    `,
  );
  $("#import-form").onsubmit = run(async (e) => {
    e.preventDefault();
    const form = new FormData();
    form.append("file", $("#csv-file").files[0]);
    const btn = $("button", e.target);
    btn.disabled = true;
    btn.textContent = "正在匯入…";
    try {
      const result = await api("/import/fitfit", { method: "POST", form });
      await loadSettings();
      modal(
        "匯入完成",
        /* HTML */ `
          <div class="completion-summary">
            <p>
              新增 ${result.workouts_added} 次訓練、${result.exercises_added}
              個動作、${result.sets_added} 組。
            </p>
            <p class="muted small">略過 ${result.workouts_skipped} 次已匯入訓練。</p>
          </div>
          ${result.warnings.map((w) => `<p class="small">${esc(w.message)}</p>`).join("")}
          <button class="btn-primary" id="import-missing">查看缺漏紀錄</button>
        `,
      );
      $("#import-missing").onclick = run(async () => {
        $("#sheet").close();
        await loadMissing();
      });
    } finally {
      btn.disabled = false;
      btn.textContent = "匯入紀錄";
    }
  });
}
async function download(path, name) {
  const r = await fetch("/api" + path, {
    headers: { Authorization: "Bearer " + store(TOKEN_KEY) },
  });
  if (!r.ok) throw new Error("下載失敗，請重新登入後重試");
  const url = URL.createObjectURL(await r.blob()),
    a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 10000);
}
