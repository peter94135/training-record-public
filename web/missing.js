"use strict";
// Missing records: drafts stay in memory, including partial saves; never invent original values.
let missingDrafts = new Map(),
  missingSaved = new Map(),
  missingSelection = null,
  missingOrder = "asc",
  missingUnit = "kg";
function missingValue(s, key) {
  const draft = missingDrafts.get(s.id);
  return draft && Object.hasOwn(draft, key) ? draft[key] : s[key];
}
async function loadMissing(exerciseId = null, blockId = null, keep = false) {
  if (state.dirty && !keep && !confirm("還有未儲存的補填資料，確定離開？")) return;
  if (!keep) {
    missingDrafts.clear();
    missingSaved.clear();
    state.dirty = false;
  }
  const view = ++renderVersion;
  const data = await api("/sets/missing");
  if (view !== renderVersion) return;
  state.missing = data;
  missingSelection = exerciseId || data.exercises[0]?.id || null;
  const ex = data.exercises.find((e) => e.id === missingSelection);
  missingUnit = ex?.default_unit || "kg";
  state.tab = "missing";
  screen(
    "補填缺漏紀錄",
    /* HTML */ `
      <div class="stack">
        <div class="row between">
          <span id="missing-progress-text"></span>
          <button class="text-btn" id="missing-order">
            ${missingOrder === "asc" ? "舊 → 新" : "新 → 舊"}
          </button>
        </div>
        <div class="progress"><span id="missing-progress-bar"></span></div>
        <div class="segmented missing-tabs">
          ${data.exercises
            .map(
              (e) =>
                `<button data-missing-ex="${e.id}" class="${e.id === missingSelection ? "on" : ""}">${esc(e.name)} · ${e.remaining}</button>`,
            )
            .join("")}
        </div>
        <div class="row between">
          <span class="small muted">輸入正數；輔助顯示為負號</span>
          <select id="missing-unit" aria-label="補填單位" style="width:85px">
            <option ${missingUnit === "kg" ? "selected" : ""}>kg</option>
            <option ${missingUnit === "lb" ? "selected" : ""}>lb</option>
          </select>
        </div>
        <div id="missing-cards" class="stack"></div>
        <button class="btn-primary" id="missing-save-all">全部儲存</button>
      </div>
    `,
  );
  back(() => navigate("settings"), "設定");
  $$(".tabbar button").forEach((b) => b.classList.toggle("active", b.dataset.tab === "settings"));
  updateMissingProgress(data);
  $$("[data-missing-ex]").forEach(
    (b) => (b.onclick = run(() => loadMissing(+b.dataset.missingEx))),
  );
  $("#missing-unit").onchange = () => (missingUnit = $("#missing-unit").value);
  $("#missing-order").onclick = () => {
    missingOrder = missingOrder === "asc" ? "desc" : "asc";
    $("#missing-order").textContent = missingOrder === "asc" ? "舊 → 新" : "新 → 舊";
    renderMissingCards();
  };
  $("#missing-save-all").onclick = run(() => saveMissing());
  renderMissingCards();
  if (blockId)
    setTimeout(
      () =>
        $(`[data-missing-card="${blockId}"]`)?.scrollIntoView({
          block: "start",
          behavior: "smooth",
        }),
      50,
    );
}
function updateMissingProgress(data) {
  const total = data.total,
    filled = Math.max(0, total - data.remaining);
  $("#missing-progress-text").textContent = `已補 ${filled} / 共 ${total} 組`;
  $("#missing-progress-bar").style.width = (total ? (filled / total) * 100 : 100) + "%";
}
function renderMissingCards() {
  let cards = state.missing.workouts.filter(
    (w) => !missingSelection || w.exercise_id === missingSelection,
  );
  if (missingOrder === "desc") cards = [...cards].reverse();
  $("#missing-cards").innerHTML =
    cards
      .map((w, index) => {
        const saved = missingSaved.get(w.workout_exercise_id);
        const day = new Date(w.date + "T12:00:00+08:00").toLocaleDateString("zh-TW", {
          timeZone: "Asia/Taipei",
          weekday: "long",
        });
        if (saved)
          return /* HTML */ `
            <details class="card saved-card" data-missing-card="${w.workout_exercise_id}">
              <summary>
                ✓ ${w.date} · 已儲存
                <br />
                <span class="small num">${esc(saved)}</span>
              </summary>
              <p class="num">${esc(saved)}</p>
              <button class="text-btn" data-reopen="${w.workout_exercise_id}">重新編輯</button>
            </details>
          `;
        return /* HTML */ `
          <section class="card" data-missing-card="${w.workout_exercise_id}">
            <div class="row between">
              <h2>
                ${w.date}
                <small class="muted">${day}</small>
              </h2>
              <span class="tag">${esc(w.name)}</span>
            </div>
            ${w.note
              ? /* HTML */ `
                  <p class="note">${esc(w.note)}</p>
                `
              : ""}
            <div class="row">
              <button class="text-btn" data-same="${w.workout_exercise_id}">整次相同</button>
              <button
                class="text-btn"
                data-previous="${w.workout_exercise_id}"
                ${index === 0 ? "disabled" : ""}
              >
                沿用上一張
              </button>
            </div>
            <div class="missing-row small muted">
              <span>組</span>
              <span>${w.kind === "assisted" ? "輔助" : "重量"}</span>
              <span>次數</span>
            </div>
            ${w.sets
              .map(
                (s, i) =>
                  `<div class="missing-row" data-missing-set="${s.id}"><span class="num muted">${s.position}</span><input data-fill-weight="${s.id}" inputmode="decimal" enterkeyhint="next" aria-label="${w.date} 第 ${s.position} 組${w.kind === "assisted" ? "輔助" : "重量"}" value="${missingValue(s, "weight") ?? ""}"><input data-fill-reps="${s.id}" inputmode="numeric" enterkeyhint="next" aria-label="${w.date} 第 ${s.position} 組次數" value="${missingValue(s, "reps") ?? ""}"></div>`,
              )
              .join("")}
            <p class="small muted" data-card-unit>
              ${w.sets
                .map((s) => missingValue(s, "unit") || missingUnit)
                .filter((v, i, a) => a.indexOf(v) === i)
                .join(" / ")}
            </p>
            <button class="btn-ghost" data-save-card="${w.workout_exercise_id}">
              儲存這次訓練
            </button>
            <p class="error" data-card-error></p>
          </section>
        `;
      })
      .join("") || empty("這個動作已沒有缺漏紀錄。");
  const find = (sid) => {
    const w = cards.find((w) => w.sets.some((s) => s.id === sid));
    return { w, s: w.sets.find((s) => s.id === sid) };
  };
  function updateInput(el) {
    const sid = +(el.dataset.fillWeight || el.dataset.fillReps),
      isWeight = !!el.dataset.fillWeight,
      { w, s } = find(sid);
    let value = el.value.trim();
    if (isWeight && value === "" && el.placeholder !== "") {
      value = el.placeholder;
      el.value = value;
    }
    if (
      value !== "" &&
      (!/^\d*\.?\d+$/.test(value) || (!isWeight && !Number.isInteger(Number(value))))
    ) {
      el.setCustomValidity("請輸入非負數字");
      el.reportValidity();
      return;
    }
    el.setCustomValidity("");
    missingDrafts.set(sid, {
      ...missingDrafts.get(sid),
      [isWeight ? "weight" : "reps"]: value === "" ? null : Number(value),
      ...(isWeight ? { unit: missingUnit } : {}),
    });
    state.dirty = true;
  }
  $$("[data-fill-weight],[data-fill-reps]").forEach((el) => {
    el.oninput = () => {
      const ph = el.placeholder;
      el.placeholder = "";
      updateInput(el);
      el.placeholder = ph;
    };
    el.onblur = () => {
      if (el.dataset.fillWeight && !el.value && el.placeholder) updateInput(el);
    };
    el.onkeydown = (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        const all = $$("[data-fill-weight],[data-fill-reps]");
        all[all.indexOf(el) + 1]?.focus();
      }
    };
  });
  $$("[data-save-card]").forEach((b) => (b.onclick = run(() => saveMissing(+b.dataset.saveCard))));
  $$("[data-same]").forEach(
    (b) =>
      (b.onclick = () => {
        const w = cards.find((w) => w.workout_exercise_id === +b.dataset.same),
          first = w.sets[0];
        modal(
          "整次相同",
          /* HTML */ `
            <form id="same-form" class="stack">
              <div class="grid2">
                <label class="field">
                  ${w.kind === "assisted" ? "輔助重量" : "重量"}（${missingUnit}）
                  <input
                    name="weight"
                    type="number"
                    min="0"
                    step="any"
                    inputmode="decimal"
                    value="${missingValue(first, "weight") ?? ""}"
                  />
                </label>
                <label class="field">
                  次數
                  <input
                    name="reps"
                    type="number"
                    min="0"
                    step="1"
                    inputmode="numeric"
                    value="${missingValue(first, "reps") ?? ""}"
                  />
                </label>
              </div>
              <button class="btn-primary">套用到這次所有組</button>
            </form>
          `,
        );
        $("#same-form").onsubmit = (e) => {
          e.preventDefault();
          const f = e.target.elements;
          w.sets.forEach((s) =>
            missingDrafts.set(s.id, {
              weight: f.weight.value === "" ? null : Number(f.weight.value),
              reps: f.reps.value === "" ? null : Number(f.reps.value),
              unit: missingUnit,
            }),
          );
          state.dirty = true;
          $("#sheet").close();
          renderMissingCards();
        };
      }),
  );
  $$("[data-previous]").forEach(
    (b) =>
      (b.onclick = () => {
        const i = cards.findIndex((w) => w.workout_exercise_id === +b.dataset.previous);
        if (i < 1) return;
        const prev = cards[i - 1];
        cards[i].sets.forEach((s, j) => {
          const source = prev.sets[Math.min(j, prev.sets.length - 1)];
          missingDrafts.set(s.id, {
            weight: missingValue(source, "weight"),
            reps: missingValue(source, "reps"),
            unit: missingValue(source, "unit") || missingUnit,
          });
        });
        state.dirty = true;
        renderMissingCards();
      }),
  );
  $$("[data-reopen]").forEach(
    (b) =>
      (b.onclick = () => {
        missingSaved.delete(+b.dataset.reopen);
        renderMissingCards();
      }),
  );
}
async function saveMissing(blockId = null) {
  const view = renderVersion;
  const cards = state.missing.workouts.filter(
    (w) =>
      (!missingSelection || w.exercise_id === missingSelection) &&
      (!blockId || w.workout_exercise_id === blockId),
  );
  const updates = cards.flatMap((w) =>
    w.sets
      .filter((s) => missingDrafts.has(s.id))
      .map((s) => ({ id: s.id, ...missingDrafts.get(s.id) })),
  );
  if (!updates.length) {
    toast("請先填入數字");
    return;
  }
  if ($$("[data-fill-weight],[data-fill-reps]").some((el) => !el.checkValidity())) {
    toast("請先修正不合法的數字");
    return;
  }
  // Each request is atomic. UI refuses oversized batches instead of partially committing them.
  if (updates.length > 500) {
    toast("一次最多 500 組，請分卡片儲存");
    return;
  }
  const buttons = $$("[data-save-card],#missing-save-all");
  buttons.forEach((b) => (b.disabled = true));
  try {
    await api("/sets/batch", { method: "PATCH", body: { sets: updates } });
    for (const w of cards) {
      for (const s of w.sets) {
        const update = updates.find((u) => u.id === s.id);
        if (update) {
          Object.assign(s, update);
          missingDrafts.delete(s.id);
        }
      }
      if (w.sets.every((s) => s.weight != null && s.reps != null))
        missingSaved.set(
          w.workout_exercise_id,
          w.sets
            .map(
              (s) =>
                `${w.kind === "assisted" ? "−" : ""}${num(s.weight)} ${s.unit || w.unit} × ${s.reps}`,
            )
            .join("、"),
        );
    }
    state.dirty = missingDrafts.size > 0;
    const refreshed = await api("/sets/missing");
    if (view !== renderVersion) return;
    updateMissingProgress(refreshed);
    $$("[data-missing-ex]").forEach((b) => {
      const ex = refreshed.exercises.find((e) => e.id === +b.dataset.missingEx),
        old = state.missing.exercises.find((e) => e.id === +b.dataset.missingEx);
      b.textContent = `${old.name} · ${ex?.remaining || 0}`;
    });
    renderMissingCards();
    toast(
      "已儲存" +
        (cards.some((w) => w.sets.some((s) => s.weight == null || s.reps == null))
          ? "，未填完整的組會留在補填清單。"
          : ""),
    );
    if (blockId) {
      const els = $$("[data-missing-card]"),
        index = els.findIndex((e) => +e.dataset.missingCard === blockId);
      els[index + 1]?.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  } catch (e) {
    const card = blockId ? $(`[data-missing-card="${blockId}"]`) : null;
    if (card) $("[data-card-error]", card).textContent = e.message;
    throw e;
  } finally {
    buttons.forEach((b) => (b.disabled = false));
  }
}
