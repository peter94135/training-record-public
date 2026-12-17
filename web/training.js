"use strict";
// Training writes are serialized per set. Failed writes stay visible and can be retried.
const pendingSets = new Map(),
  setTimers = new Map(),
  setQueues = new Map(),
  exerciseUnits = new Map();
async function flushSet(id) {
  const invalid = $$(`[data-set="${id}"] input`).find((el) => !el.checkValidity());
  if (invalid) {
    invalid.reportValidity();
    throw new Error("請先修正重量或次數");
  }
  clearTimeout(setTimers.get(id));
  setTimers.delete(id);
  const previous = setQueues.get(id) || Promise.resolve();
  const work = previous
    .catch(() => {})
    .then(async () => {
      const patch = pendingSets.get(id);
      if (!patch) return;
      pendingSets.delete(id);
      const row = $(`[data-set="${id}"]`);
      try {
        const result = await api("/sets/" + id, { method: "PATCH", body: patch });
        if (row) {
          const unitLabel = $(".set-unit", row),
            headUnit = exerciseUnits.get(+row.closest("[data-we]")?.dataset.we);
          if (unitLabel)
            unitLabel.textContent = result.unit && result.unit !== headUnit ? result.unit : "";
          row.classList.remove("failed");
          $(".set-error", row)?.remove();
          row.classList.toggle("saved", result.done);
          const check = $("[data-done]", row);
          if (check) {
            check.classList.toggle("done", result.done);
            check.setAttribute("aria-pressed", String(result.done));
          }
          let marker = $(".pr-mark", row);
          if (!marker && result.prs.length) {
            marker = document.createElement("span");
            marker.className = "pr-mark";
            row.append(marker);
          }
          if (marker)
            marker.textContent = result.prs.length
              ? "PR · " + result.prs.map((p) => prNames[p.type]).join("、")
              : "";
        }
        const s = state.workout?.exercises.flatMap((e) => e.sets).find((s) => s.id === id);
        if (s) Object.assign(s, result);
        if (patch.done && state.workout?.status === "active") {
          const block = state.workout.exercises.find((e) => e.sets.some((s) => s.id === id));
          startRest(block.exercise.rest_seconds ?? state.settings?.rest_seconds ?? 90);
        }
      } catch (e) {
        pendingSets.set(id, { ...patch, ...pendingSets.get(id) });
        if (row) {
          row.classList.add("failed");
          let error = $(".set-error", row);
          if (!error) {
            error = document.createElement("button");
            error.className = "set-error";
            row.append(error);
          }
          error.textContent = e.message + " · 點此重試";
          error.onclick = run(() => flushSet(id));
        }
        throw e;
      }
    });
  setQueues.set(id, work);
  try {
    await work;
  } finally {
    if (setQueues.get(id) === work) setQueues.delete(id);
  }
}
function scheduleSet(id, patch, immediate = false) {
  pendingSets.set(id, { ...pendingSets.get(id), ...patch });
  clearTimeout(setTimers.get(id));
  if (immediate) return flushSet(id);
  setTimers.set(
    id,
    setTimeout(() => run(() => flushSet(id))(), 400),
  );
}
async function flushAll() {
  const invalid = $$(".set-grid input").find((el) => !el.checkValidity());
  if (invalid) {
    invalid.reportValidity();
    throw new Error("請先修正重量或次數");
  }
  await Promise.all([...new Set([...pendingSets.keys(), ...setQueues.keys()])].map(flushSet));
}
window.addEventListener("beforeunload", (e) => {
  if (pendingSets.size || setQueues.size) {
    e.preventDefault();
    e.returnValue = "";
  }
});

async function loadTraining() {
  const view = ++renderVersion;
  const w = await api("/workouts/active");
  if (view !== renderVersion) return;
  if (w) {
    await editWorkout(w.id, w);
    return;
  }
  const since = new Date(Date.parse(todayISO()) - 42 * 864e5).toISOString().slice(0, 10),
    [rows, recent, routines] = await Promise.all([api("/workouts?limit=5"), api("/workouts?from=" + since), routineCards()]),
    [next, ...others] = rotation(recent);
  if (view !== renderVersion) return;
  screen(
    "訓練",
    /* HTML */ `
      ${next
        ? /* HTML */ `
            <section class="card rotation-card" aria-label="今天輪到">
              <div class="card-head">
                <h2>今天輪到</h2>
                <span class="small muted">帶入上次的動作和數字</span>
              </div>
              <button class="btn-primary" id="rotation-next" data-repeat="${next.id}">
                ${esc(next.name)}<span>上次 ${shortDay(next.date)}・${agoText(next.days)}</span>
              </button>
              ${others.length
                ? /* HTML */ `
                    <div class="chips">
                      ${others
                        .map(
                          (g) =>
                            `<button class="chip" data-repeat="${g.id}" aria-label="開始${esc(g.name)}，上次 ${g.date}">${esc(g.name)}<span class="muted">${agoText(g.days)}</span></button>`,
                        )
                        .join("")}
                    </div>
                  `
                : ""}
            </section>
          `
        : ""}
      <form id="start-form" class="card start-card">
        <div class="card-head">
          <h2>開始訓練</h2>
          <span class="small muted">${dayLabel(todayISO())}</span>
        </div>
        <input
          id="start-name"
          aria-label="訓練名稱"
          placeholder="訓練名稱（選填）"
          maxlength="200"
        />
        <button class="btn-primary" id="start-workout" type="submit">開始空白訓練</button>
      </form>
      <div id="routine-cards" class="stack">${routines}</div>
      <section>
        <div class="section-head">
          <h2>最近訓練</h2>
          <span class="small muted">再做一次</span>
        </div>
        <div class="rec-list">
          ${rows
            .map(
              (w) =>
                `<div class="rec recent-rec"><button class="rec-open" data-workout="${w.id}"><span class="rec-title">${esc(w.name)}</span><span class="rec-sub">${w.date}・${w.exercise_count} 動作・${w.set_count} 組</span></button><button class="text-btn" data-repeat="${w.id}" aria-label="再做一次 ${esc(w.name)} ${w.date}">開始</button></div>`,
            )
            .join("") || empty("尚無訓練紀錄")}
        </div>
      </section>
    `,
  );
  $("#start-form").onsubmit = run((e) => {
    e.preventDefault();
    return beginWorkout({ name: $("#start-name").value.trim() || "訓練" });
  });
  $$("[data-repeat]").forEach(
    (b) => (b.onclick = run(() => beginWorkout({ copy_from_workout_id: +b.dataset.repeat }))),
  );
  bindWorkouts();
  bindRoutines();
}
async function beginWorkout(body) {
  const w = await api("/workouts", { method: "POST", body });
  if (w.status === "active") {
    state.tab = "training";
    store(TAB_KEY, "training");
    $$(".tabbar button").forEach((b) => b.classList.toggle("active", b.dataset.tab === "training"));
  }
  await editWorkout(w.id);
  if (w.status === "active") watchReminder();
}
// 網頁無法開啟 Apple Watch 的體能訓練，只能在開始時提醒；重新整理或回到進行中的訓練不再跳出。
function watchReminder() {
  modal(
    "開啟 Apple Watch 體能訓練",
    /* HTML */ `
      <p>在手錶打開「體能訓練」，選「傳統肌力訓練」開始記錄。</p>
      <button class="btn-primary" id="watch-ready">已開啟，開始訓練</button>
    `,
    { centered: true },
  );
  $("#watch-ready").onclick = () => $("#sheet").close();
}
async function editWorkout(id, loaded = null) {
  const view = ++renderVersion;
  await flushAll();
  const w = loaded ?? (await api("/workouts/" + id));
  if (view !== renderVersion) return;
  const same = state.workout?.id === id && !!$("#workout-exercises");
  state.workout = w;
  screen(
    w.status === "active" ? "進行中的訓練" : "編輯訓練",
    /* HTML */ `
      <div class="workout-editor stack">
        <section class="card workout-heading">
          <div class="card-head">
            <button class="title-button" id="edit-workout-info">
              ${esc(w.name)}
              <span>編輯</span>
            </button>
            <strong id="elapsed" class="timer-value"></strong>
          </div>
          <p class="small muted">${w.date}・${w.exercises.length} 個動作</p>
          ${w.note
            ? /* HTML */ `
                <p class="note">${esc(w.note)}</p>
              `
            : ""}
        </section>
        <div id="workout-exercises" class="stack">
          ${w.exercises
            .map((we) => {
              const ex = we.exercise,
                unit = ex.default_unit;
              exerciseUnits.set(we.id, unit);
              return /* HTML */ `
                <section class="card exercise-card" data-we="${we.id}">
                  <div class="row between">
                    <h2>${esc(ex.name)}</h2>
                    <button
                      class="icon-btn"
                      data-block-menu="${we.id}"
                      aria-label="${esc(ex.name)}設定"
                    >
                      <svg viewBox="0 0 24 24" aria-hidden="true">
                        <path d="M5 12h.01M12 12h.01M19 12h.01" />
                      </svg>
                    </button>
                  </div>
                  ${we.note
                    ? /* HTML */ `
                        <p class="note">${esc(we.note)}</p>
                      `
                    : ""}${ex.kind === "assisted"
                    ? /* HTML */ `
                        <p class="small muted bw-hint">
                          重量欄填輔助重量；實際負重 = 體重 −
                          輔助${w.bodyweight_used == null
                            ? "（尚無體重紀錄）"
                            : `（目前用 ${num(w.bodyweight_used)} kg，同步健康資料後會更新）`}
                        </p>
                      `
                    : ""}${w.status === "active" && progressHint(we, state.settings?.weight_step)
                    ? /* HTML */ `
                        <p class="small progress-hint">${esc(progressHint(we, state.settings?.weight_step))}</p>
                      `
                    : ""}
                  <div class="set-grid set-head">
                    <span>組</span>
                    <span>上次</span>
                    <span class="weight-heading">
                      ${ex.kind === "assisted" ? "輔助" : "重量"} ${unit}
                    </span>
                    <span>次數</span>
                    <span>完成</span>
                  </div>
                  ${we.sets
                    .map((s, i) => {
                      const last = lastSets(we)[i],
                        { tag, name } = setLabels(we.sets)[i];
                      return /* HTML */ `
                        <div class="set-grid ${s.done ? "saved" : ""}" data-set="${s.id}">
                          <button data-type="${s.id}" aria-label="${name}選項">${tag}</button>
                          <button class="last" data-last="${s.id}" title="帶入上次數字">
                            ${last ? esc(setText(last, ex)) : "—"}
                          </button>
                          <input
                            data-weight="${s.id}"
                            aria-label="${name}${ex.kind === "assisted" ? "輔助重量" : "重量"}"
                            inputmode="decimal"
                            type="text"
                            value="${s.weight ?? ""}"
                            ${ex.kind === "bodyweight_reps" ? "disabled" : ""}
                          />
                          <input
                            data-reps="${s.id}"
                            aria-label="${name}次數"
                            inputmode="numeric"
                            type="text"
                            value="${s.reps ?? ""}"
                          />
                          <button
                            data-done="${s.id}"
                            class="${s.done ? "done" : ""}"
                            aria-pressed="${s.done}"
                            aria-label="完成${name}"
                          >
                            ✓
                          </button>
                          ${
                            // 不留空白，讓 .set-unit:empty 隱藏；否則多一列格線間距，存檔後才消失。
                            `<span class="small muted set-unit">${s.unit && s.unit !== unit ? s.unit : ""}</span>`
                          }
                          ${s.prs?.length
                            ? /* HTML */ `
                                <span class="pr-mark">
                                  PR · ${s.prs.map((p) => prNames[p.type]).join("、")}
                                </span>
                              `
                            : ""}
                        </div>
                      `;
                    })
                    .join("")}
                  <div class="row between set-actions">
                    <button class="text-btn add-set" data-add-set="${we.id}">＋ 加一組</button>
                  </div>
                </section>
              `;
            })
            .join("")}
        </div>
        <div class="grid2 workout-buttons">
          <button class="btn-ghost" id="add-workout-exercise">＋ 加動作</button>
          <button class="btn-primary" id="finish-workout">
            ${w.status === "active" ? "結束訓練" : "完成編輯"}
          </button>
        </div>
        <button class="text-btn danger-ghost" id="delete-workout">刪除這次訓練</button>
      </div>
    `,
    same,
  );
  if (w.status !== "active") back(() => showWorkout(id));
  updateElapsed();
  $("#edit-workout-info").onclick = () => workoutInfo(w);
  const lookup = (sid) => {
    const block = w.exercises.find((we) => we.sets.some((s) => s.id === sid));
    return { block, s: block.sets.find((s) => s.id === sid) };
  };
  $$("[data-weight],[data-reps]").forEach(
    (input) =>
      (input.oninput = () => {
        const sid = +(input.dataset.weight || input.dataset.reps),
          { block, s } = lookup(sid),
          isWeight = !!input.dataset.weight;
        if (
          input.value !== "" &&
          (!/^\d*\.?\d+$/.test(input.value) ||
            (!isWeight && !Number.isInteger(Number(input.value))))
        ) {
          input.setCustomValidity("請輸入非負數字");
          input.reportValidity();
          return;
        }
        input.setCustomValidity("");
        scheduleSet(sid, {
          [isWeight ? "weight" : "reps"]: input.value === "" ? null : Number(input.value),
          ...(isWeight ? { unit: s.unit || exerciseUnits.get(block.id) } : {}),
        });
      }),
  );
  $$("[data-done]").forEach(
    (b) =>
      (b.onclick = run(async () => {
        const sid = +b.dataset.done,
          { block, s } = lookup(sid),
          row = b.closest("[data-set]");
        if (!s.done) {
          const wi = $("[data-weight]", row),
            ri = $("[data-reps]", row),
            weighted = block.exercise.kind !== "bodyweight_reps";
          if (ri.value === "" || (weighted && wi.value === "")) {
            toast("請先填" + (weighted ? "重量和" : "") + "次數，或點「上次」帶入紀錄");
            (weighted && wi.value === "" ? wi : ri).focus();
            return;
          }
        }
        await flushSet(sid);
        await scheduleSet(sid, { done: !s.done }, true);
      })),
  );
  $$("[data-last]").forEach(
    (b) =>
      (b.onclick = run(async () => {
        const sid = +b.dataset.last,
          { block, s } = lookup(sid),
          last = lastSets(block)[block.sets.indexOf(s)];
        if (!last) return;
        const row = b.closest("[data-set]");
        $("[data-weight]", row).value = last.weight ?? "";
        $("[data-reps]", row).value = last.reps ?? "";
        await scheduleSet(sid, { weight: last.weight, reps: last.reps, unit: last.unit }, true);
      })),
  );
  $$("[data-type]").forEach(
    (b) =>
      (b.onclick = () => {
        const { block, s } = lookup(+b.dataset.type);
        setOptions(s, w.id, setLabels(block.sets)[block.sets.indexOf(s)].name);
      }),
  );
  $$("[data-add-set]").forEach(
    (b) =>
      (b.onclick = run(async () => {
        await flushAll();
        await api("/workout-exercises/" + b.dataset.addSet + "/sets", { method: "POST" });
        await editWorkout(w.id);
      })),
  );
  $$("[data-block-menu]").forEach(
    (b) =>
      (b.onclick = () =>
        blockOptions(
          w.exercises.find((e) => e.id === +b.dataset.blockMenu),
          w.id,
        )),
  );
  $("#add-workout-exercise").onclick = run(() => exercisePicker(w.id));
  $("#finish-workout").onclick = run(async () => {
    await flushAll();
    if (w.status === "active") {
      const undone = w.exercises.flatMap((we) => we.sets).filter((s) => !s.done).length;
      if (undone && !confirm(`還有 ${undone} 組沒打勾，結束後會刪除，確定結束？`)) return;
    }
    const result = await api("/workouts/" + w.id + "/finish", { method: "POST" });
    stopRest();
    state.workout = null;
    await showWorkout(w.id);
    modal(
      "訓練完成",
      /* HTML */ `
        <div class="completion-summary">
          <h2>${result.set_count} 組 · ${duration(result.duration_seconds)}</h2>
          <p>總容量 ${num(result.volume)} kg</p>
        </div>
        <h2>和上次比較</h2>
        ${result.comparisons
          .map(
            (c) =>
              `<p>${esc(c.name)} · ${c.metric} ${c.delta > 0 ? "+" : ""}${num(c.delta)} ${c.unit} <small class="muted">上次 ${c.date}</small></p>`,
          )
          .join("") || '<p class="small muted">尚無可比較的上次紀錄。</p>'}
        <h2>本次個人紀錄</h2>
        ${result.prs
          .map(
            (p) =>
              `<p class="small">${esc(p.exercise_name)} · ${prNames[p.type]} ${prText(p.type, p.value, result.exercises.find((b) => b.exercise.id === p.exercise_id)?.exercise.default_unit, p.assistance_kg)}</p>`,
          )
          .join("") || '<p class="muted small">本次沒有新增個人紀錄。</p>'}
      `,
    );
  });
  $("#delete-workout").onclick = run(() => removeWorkout(w.id));
}
function workoutInfo(w) {
  modal(
    "訓練資料",
    /* HTML */ `
      <form id="workout-info-form" class="stack">
        <label class="field">
          名稱
          <input name="name" value="${esc(w.name)}" required />
        </label>
        <label class="field">
          日期
          <input name="date" type="date" max="${todayISO()}" value="${w.date}" required />
        </label>
        <label class="field">
          時長（分鐘）
          <input
            name="duration"
            type="number"
            min="0"
            step="0.01"
            value="${w.duration_seconds == null ? "" : (w.duration_seconds / 60).toFixed(2)}"
          />
        </label>
        <label class="field">
          備註
          <textarea name="note">${esc(w.note)}</textarea>
        </label>
        <button class="btn-primary">儲存</button>
      </form>
    `,
  );
  $("#workout-info-form").onsubmit = run(async (e) => {
    e.preventDefault();
    const f = e.target;
    await api("/workouts/" + w.id, {
      method: "PATCH",
      body: {
        name: f.elements.name.value,
        date: f.elements.date.value,
        note: f.elements.note.value,
        duration_seconds:
          f.elements.duration.value === ""
            ? null
            : Math.round(Number(f.elements.duration.value) * 60),
      },
    });
    $("#sheet").close();
    await editWorkout(w.id);
  });
}
function setOptions(s, workoutId, title) {
  modal(
    title,
    /* HTML */ `
      <div class="grid2">
        ${[
          ["normal", "一般"],
          ["warmup", "暖身"],
          ["drop", "遞減"],
          ["failure", "力竭"],
        ]
          .map(
            ([type, label]) =>
              `<button class="btn-ghost" data-set-type="${type}">${label}</button>`,
          )
          .join("")}
      </div>
      <form id="set-extra" class="stack">
        <label class="field">
          RPE（0–10）
          <input name="rpe" type="number" min="0" max="10" step="0.5" value="${s.rpe ?? ""}" />
        </label>
        <label class="field">
          備註
          <textarea name="note">${esc(s.note)}</textarea>
        </label>
        <button class="btn-primary">儲存</button>
      </form>
      <button class="text-btn danger-ghost" id="remove-set">刪除這一組</button>
    `,
  );
  $$("[data-set-type]").forEach(
    (b) =>
      (b.onclick = run(async () => {
        await scheduleSet(s.id, { set_type: b.dataset.setType }, true);
        $("#sheet").close();
        await editWorkout(workoutId);
      })),
  );
  $("#set-extra").onsubmit = run(async (e) => {
    e.preventDefault();
    await scheduleSet(
      s.id,
      {
        rpe: e.target.elements.rpe.value === "" ? null : Number(e.target.elements.rpe.value),
        note: e.target.elements.note.value,
      },
      true,
    );
    $("#sheet").close();
    await editWorkout(workoutId);
  });
  $("#remove-set").onclick = run(async () => {
    await flushSet(s.id);
    await api("/sets/" + s.id, { method: "DELETE" });
    $("#sheet").close();
    await editWorkout(workoutId);
  });
}
function blockOptions(we, workoutId, draft = null) {
  const blocks = state.workout.exercises,
    index = blocks.findIndex((b) => b.id === we.id),
    unitNow = exerciseUnits.get(we.id) || we.exercise.default_unit;
  modal(
    "動作設定",
    /* HTML */ `
      <form id="block-form" class="stack">
        <div class="field">
          動作
          <div class="setting-line">
            <strong>${esc(we.exercise.name)}</strong>
            <button type="button" class="btn-ghost btn-small" id="swap-exercise">換動作</button>
          </div>
        </div>
        <div class="field">
          順序
          <div class="order-line">
            <button
              type="button"
              class="btn-ghost btn-small"
              id="move-up"
              ${index <= 0 ? "disabled" : ""}
            >
              ↑ 上移
            </button>
            <span class="num">第 ${index + 1} 個，共 ${blocks.length} 個</span>
            <button
              type="button"
              class="btn-ghost btn-small"
              id="move-down"
              ${index >= blocks.length - 1 ? "disabled" : ""}
            >
              ↓ 下移
            </button>
          </div>
        </div>
        <div class="field">
          單位
          <div class="segmented unit-switch" role="group" aria-label="重量單位">
            ${["kg", "lb"]
              .map(
                (u) =>
                  `<button type="button" data-block-unit="${u}" class="${u === unitNow ? "on" : ""}" aria-pressed="${u === unitNow}">${u}</button>`,
              )
              .join("")}
          </div>
          <span class="small muted">
            切換後這個動作預設用此單位；這次已填的數字不換算，直接改用新單位。
          </span>
        </div>
        <label class="field">
          動作備註
          <textarea name="note">${esc(draft?.note ?? we.note)}</textarea>
        </label>
        <label class="field">
          休息秒數
          <input
            name="rest"
            type="number"
            min="0"
            max="3600"
            value="${draft?.rest ?? we.exercise.rest_seconds ?? ""}"
            placeholder="使用預設"
          />
        </label>
        <button class="btn-primary">儲存</button>
      </form>
      <button class="text-btn danger-ghost" id="remove-block">移除此動作與所有組</button>
    `,
  );
  const f = $("#block-form").elements;
  const move = (step) =>
    run(async () => {
      const keep = { note: f.note.value, rest: f.rest.value };
      await flushAll();
      await api("/workout-exercises/" + we.id, {
        method: "PATCH",
        body: { position: index + 1 + step },
      });
      await editWorkout(workoutId);
      blockOptions(
        state.workout.exercises.find((b) => b.id === we.id),
        workoutId,
        keep,
      );
    });
  $("#move-up").onclick = move(-1);
  $("#move-down").onclick = move(1);
  $$("[data-block-unit]").forEach(
    (b) =>
      (b.onclick = run(async () => {
        const unit = b.dataset.blockUnit;
        if (unit === unitNow) return;
        const keep = { note: f.note.value, rest: f.rest.value };
        await flushAll();
        await api("/workout-exercises/" + we.id + "/unit?unit=" + unit, { method: "PUT" });
        exerciseUnits.set(we.id, unit);
        toast(`${we.exercise.name} 改用 ${unit}`);
        await editWorkout(workoutId);
        blockOptions(
          state.workout.exercises.find((x) => x.id === we.id),
          workoutId,
          keep,
        );
      })),
  );
  $("#swap-exercise").onclick = run(() => exercisePicker(workoutId, we));
  $("#block-form").onsubmit = run(async (e) => {
    e.preventDefault();
    await api("/workout-exercises/" + we.id, { method: "PATCH", body: { note: f.note.value } });
    await api("/exercises/" + we.exercise_id, {
      method: "PATCH",
      body: { rest_seconds: f.rest.value === "" ? null : Number(f.rest.value) },
    });
    $("#sheet").close();
    await editWorkout(workoutId);
  });
  $("#remove-block").onclick = run(async () => {
    if (!confirm("移除此動作與底下所有組？")) return;
    await flushAll();
    await api("/workout-exercises/" + we.id, { method: "DELETE" });
    $("#sheet").close();
    await editWorkout(workoutId);
  });
}
async function exercisePicker(workoutId, swap = null) {
  const rows = (await api("/exercises")).filter((e) => !e.archived),
    muscles = state.meta.muscles.filter((m) => rows.some((e) => e.muscle_group === m));
  let muscle = swap ? swap.exercise.muscle_group : "";
  const inWorkout = new Set(state.workout?.exercises.map((b) => b.exercise_id));
  modal(
    swap ? "換成其他動作" : "加動作",
    /* HTML */ `
      <input id="pick-search" type="search" placeholder="搜尋動作" aria-label="搜尋動作" />
      <div class="chips" role="group" aria-label="依肌群篩選">
        ${["", ...muscles]
          .map(
            (m) =>
              `<button type="button" class="chip" data-pick-muscle="${esc(m)}">${m ? `<i class="swatch" style="background:${color(m)}"></i>${esc(m)}` : "全部"}</button>`,
          )
          .join("")}
      </div>
      <div id="pick-list" class="picker-list grouped-list"></div>
      <button class="btn-ghost" id="pick-new">新增動作</button>
    `,
  );
  const choose = async (id) => {
    await flushAll();
    if (swap)
      await api("/workout-exercises/" + swap.id, { method: "PATCH", body: { exercise_id: id } });
    else
      await api("/workouts/" + workoutId + "/exercises", {
        method: "POST",
        body: { exercise_id: id },
      });
    $("#sheet").close();
    await editWorkout(workoutId);
  };
  const render = () => {
    const q = $("#pick-search").value.trim();
    $$("[data-pick-muscle]").forEach((b) => {
      b.classList.toggle("on", b.dataset.pickMuscle === muscle);
      b.setAttribute("aria-pressed", String(b.dataset.pickMuscle === muscle));
    });
    const shown = rows.filter((e) => e.name.includes(q) && (!muscle || e.muscle_group === muscle));
    $("#pick-list").innerHTML =
      muscles
        .map((m) => {
          const es = shown.filter((e) => e.muscle_group === m);
          return es.length
            ? /* HTML */ `
                <section>
                  ${muscle
                    ? ""
                    : /* HTML */ `
                        <div class="section-head group-label">
                          <h2>
                            <i class="swatch" style="background:${color(m)}"></i>
                            ${m}
                          </h2>
                          <span>${es.length}</span>
                        </div>
                      `}
                  <div class="rec-list">
                    ${es
                      .map((e) => {
                        const used = swap && inWorkout.has(e.id);
                        return /* HTML */ `
                          <button class="list-item" data-pick="${e.id}" ${used ? "disabled" : ""}>
                            ${esc(e.name)}
                            <span class="small muted">
                              ${swap?.exercise_id === e.id
                                ? "目前的動作"
                                : used
                                  ? "已在這次訓練"
                                  : e.last_date
                                    ? e.last_date + " 最近一次"
                                    : "尚未記錄"}
                            </span>
                          </button>
                        `;
                      })
                      .join("")}
                  </div>
                </section>
              `
            : "";
        })
        .join("") || empty("找不到動作，可直接新增");
    $$("[data-pick]").forEach((b) => (b.onclick = run(() => choose(+b.dataset.pick))));
  };
  $("#pick-search").oninput = render;
  $$("[data-pick-muscle]").forEach(
    (b) =>
      (b.onclick = () => {
        muscle = b.dataset.pickMuscle;
        render();
        $("#pick-list").scrollTop = 0;
      }),
  );
  render();
  $("#pick-new").onclick = () => editExercise(null, (ex) => choose(ex.id));
}
function editExercise(ex = null, onSave = null) {
  const options = (values, value) =>
    values.map((v) => `<option ${v === value ? "selected" : ""}>${esc(v)}</option>`).join("");
  modal(
    ex ? "編輯動作" : "新增動作",
    /* HTML */ `
      <form id="exercise-form" class="stack">
        <label class="field">
          名稱
          <input name="name" required value="${esc(ex?.name)}" />
        </label>
        <div class="grid2">
          <label class="field">
            肌群
            <select name="muscle_group">
              ${options(state.meta.muscles, ex?.muscle_group || "其他")}
            </select>
          </label>
          <label class="field">
            器材
            <select name="equipment">
              ${options(state.meta.equipment, ex?.equipment || "其他")}
            </select>
          </label>
        </div>
        <label class="field">
          紀錄方式
          <select name="kind">
            ${[
              ["weight_reps", "重量與次數"],
              ["bodyweight_reps", "自重次數"],
              ["assisted", "輔助重量與次數"],
            ]
              .map(
                ([v, l]) =>
                  `<option value="${v}" ${ex?.kind === v ? "selected" : ""}>${l}</option>`,
              )
              .join("")}
          </select>
        </label>
        <div class="grid2">
          <label class="field">
            預設單位
            <select name="default_unit">
              ${options(["kg", "lb"], ex?.default_unit || state.settings?.default_unit || "kg")}
            </select>
          </label>
          <label class="field">
            休息秒數
            <input
              name="rest_seconds"
              type="number"
              min="0"
              max="3600"
              value="${ex?.rest_seconds ?? ""}"
              placeholder="使用預設"
            />
          </label>
        </div>
        <label class="field">
          備註
          <textarea name="note">${esc(ex?.note)}</textarea>
        </label>
        <button class="btn-primary">儲存</button>
      </form>
      ${ex ? '<button class="btn-ghost" id="merge-exercise">合併至其他動作</button>' : ""}
    `,
  );
  $("#exercise-form").onsubmit = run(async (e) => {
    e.preventDefault();
    const body = Object.fromEntries(new FormData(e.target));
    body.rest_seconds = body.rest_seconds === "" ? null : Number(body.rest_seconds);
    const out = await api("/exercises" + (ex ? "/" + ex.id : ""), {
      method: ex ? "PATCH" : "POST",
      body,
    });
    $("#sheet").close();
    if (onSave) await onSave(out);
    else if (ex) await showExercise(ex.id);
    else await loadExercises();
  });
  if (ex) $("#merge-exercise").onclick = run(() => mergeExercise(ex));
}
function workoutActions(w) {
  $("#workout-actions").innerHTML =
    '<div class="grid2 detail-bar"><button class="btn-ghost" id="edit-history">編輯紀錄</button><button class="btn-primary" id="repeat-history">再做一次</button></div><div class="row between"><button class="text-btn" id="save-routine">存成範本</button><button class="text-btn danger-ghost" id="delete-history">刪除訓練</button></div>';
  $("#edit-history").onclick = run(() => editWorkout(w.id));
  $("#repeat-history").onclick = run(() => beginWorkout({ copy_from_workout_id: w.id }));
  $("#save-routine").onclick = run(() => saveRoutine(w.id));
  $("#delete-history").onclick = run(() => removeWorkout(w.id));
}
async function removeWorkout(id) {
  if (!confirm("確定刪除這次訓練與所有組？")) return;
  await flushAll();
  await api("/workouts/" + id, { method: "DELETE" });
  if (state.workout?.id === id) {
    state.workout = null;
    stopRest();
  }
  await navigate("records");
}
function openBackdate() {
  modal(
    "補登過去的訓練",
    /* HTML */ `
      <form id="backdate-form" class="stack">
        <label class="field">
          日期
          <input
            name="date"
            type="date"
            value="${state.day || todayISO()}"
            max="${todayISO()}"
            required
          />
        </label>
        <label class="field">
          訓練名稱
          <input name="name" value="訓練" required />
        </label>
        <button class="btn-primary">建立紀錄</button>
      </form>
    `,
  );
  $("#backdate-form").onsubmit = run(async (e) => {
    e.preventDefault();
    await beginWorkout(Object.fromEntries(new FormData(e.target)));
    $("#sheet").close();
  });
}
