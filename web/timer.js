"use strict";
let audioContext = null;
function prepareAudio() {
  try {
    audioContext = audioContext || new (window.AudioContext || window.webkitAudioContext)();
    audioContext.resume().catch(() => {});
  } catch {}
}
document.addEventListener("pointerdown", prepareAudio, { once: true });
// 休息計時存「結束時間,開始時間」。時間到只提醒一次，之後改成往上數已休息多久，直到下一組打勾或按「結束」。
function startRest(seconds) {
  if (seconds <= 0) {
    stopRest();
    return;
  }
  const now = Date.now();
  setRestEnd(now + seconds * 1000, now);
}
function setRestEnd(end, begin) {
  store(REST_KEY, `${end},${begin || ""}`);
  syncReminder(end);
  updateRest();
}
function stopRest() {
  store(REST_KEY, null);
  $("#rest").hidden = true;
  return syncReminder(null);
}
let restAlerted = 0;
const clock = (sec) => `${Math.floor(sec / 60)}:${pad(sec % 60)}`;
function restAlert() {
  navigator.vibrate?.([200, 100, 200]);
  try {
    const osc = audioContext.createOscillator(),
      gain = audioContext.createGain();
    osc.connect(gain);
    gain.connect(audioContext.destination);
    gain.gain.value = 0.08;
    osc.frequency.value = 880;
    osc.start();
    osc.stop(audioContext.currentTime + 0.25);
  } catch {}
  toast("休息時間到，準備下一組");
}
function updateRest() {
  const [end, begin] = String(store(REST_KEY) || "")
    .split(",")
    .map(Number);
  if (!end) {
    $("#rest").hidden = true;
    return;
  }
  const now = Date.now(),
    remain = Math.ceil((end - now) / 1000),
    rested = begin ? Math.floor((now - begin) / 1000) : null;
  const box = $("#rest");
  box.hidden = false;
  if (remain > 0) {
    box.classList.remove("over");
    box.innerHTML = /* HTML */ `
      <strong>休息 ${clock(remain)}</strong>
      <button id="rest-minus">−15</button>
      <button id="rest-plus">＋15</button>
      <button id="rest-skip">跳過</button>
    `;
    $("#rest-minus").onclick = () => {
      setRestEnd(end - 15000, begin);
    };
    $("#rest-plus").onclick = () => {
      setRestEnd(end + 15000, begin);
    };
    $("#rest-skip").onclick = stopRest;
    return;
  }
  const over = Math.floor((now - end) / 1000);
  if (restAlerted !== end) {
    restAlerted = end;
    if (over < 10) restAlert();
  }
  if (over > 3600) {
    stopRest();
    return;
  }
  box.classList.add("over");
  box.innerHTML = /* HTML */ `
    <strong>${rested == null ? "超過 " + clock(over) : "已休息 " + clock(rested)}</strong>
    ${rested == null
      ? ""
      : /* HTML */ `
          <span class="rest-over">超過 ${clock(over)}</span>
        `}
    <button id="rest-skip">結束</button>
  `;
  $("#rest-skip").onclick = stopRest;
}
function updateElapsed() {
  if ($("#elapsed") && state.workout?.started_at && state.workout.status === "active") {
    const s = Math.max(
      0,
      Math.floor((Date.now() - new Date(state.workout.started_at).getTime()) / 1000),
    );
    $("#elapsed").textContent =
      `${Math.floor(s / 3600)}:${pad(Math.floor((s % 3600) / 60))}:${pad(s % 60)}`;
  }
}
setInterval(() => {
  updateRest();
  updateElapsed();
}, 500);
document.addEventListener("visibilitychange", () => {
  if (!document.hidden) {
    updateRest();
    updateElapsed();
  }
});

const PUSH_ENABLED = "training.push";
let reminderQueue = Promise.resolve();
function syncReminder(end) {
  if (!store(PUSH_ENABLED)) return Promise.resolve();
  reminderQueue = reminderQueue
    .catch(() => {})
    .then(async () => {
      const registration = await navigator.serviceWorker.ready;
      const subscription = await registration.pushManager.getSubscription();
      if (!subscription) throw new Error("請到設定重新啟用鎖定畫面提醒");
      await api("/reminders", {
        method: "PUT",
        body: { subscription: subscription.toJSON(), due: end ? Math.ceil(end / 1000) : null },
      });
    })
    .catch((error) => toast("鎖定畫面提醒未同步：" + error.message));
  return reminderQueue;
}
async function togglePush() {
  if (!("PushManager" in window) || !("Notification" in window) || !navigator.serviceWorker)
    throw new Error("iPhone 請從主畫面開啟訓練紀錄，再啟用通知");
  if (store(PUSH_ENABLED)) {
    const registration = await navigator.serviceWorker.ready;
    const sub = await registration.pushManager.getSubscription();
    if (sub) {
      await api("/reminders", { method: "PUT", body: { subscription: sub.toJSON(), due: null } });
      await sub.unsubscribe();
    }
    store(PUSH_ENABLED, null);
  } else {
    if ((await Notification.requestPermission()) !== "granted")
      throw new Error("請在系統設定允許訓練紀錄通知");
    const reg = await navigator.serviceWorker.ready;
    const { key } = await api("/reminders/key");
    const bytes = Uint8Array.from(atob(key.replace(/-/g, "+").replace(/_/g, "/") + "="), (c) =>
      c.charCodeAt(0),
    );
    await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: bytes });
    store(PUSH_ENABLED, "1");
    const end = Number(store(REST_KEY)?.split(",")[0]);
    if (end > Date.now()) await syncReminder(end);
  }
  await loadSettings();
}
