const kiosk = document.querySelector(".kiosk");
const byId = (id) => document.getElementById(id);
const buttons = [...kiosk.querySelectorAll("[data-action]")];
const shots = [...byId("shot-list").children];
const preview = byId("preview");
const standby = byId("standby");
const finalPhoto = byId("final-photo");
const countdown = byId("countdown");
const summaries = {
  idle: "카메라 앞 가까이 다가오면 촬영이 준비돼요.",
  ready: "프레임을 고르고 촬영을 시작하세요.",
  composing: "네 장의 사진을 한 장으로 합치고 있어요.",
  result: "네 컷 완성! 사진을 받아가세요.",
};
let activePhase = null;
let activePhoto = null;
let previewUrl = null;
let requestInFlight = false;

function enableButtons(phase) {
  const actions = {
    idle: ["wake"],
    ready: ["theme", "start", "finish"],
    result: ["start", "finish"],
    error: ["start", "finish"],
  }[phase] || [];
  for (const button of buttons) {
    const action = button.dataset.action;
    button.hidden = !actions.includes(action);
    button.disabled = requestInFlight || button.hidden;
    if (action === "start") {
      button.textContent = ["result", "error"].includes(phase) ? "다시 찍기" : "촬영 시작";
    }
  }
}

function update(state) {
  const {phase, shot, distance_cm: distance, photo_id: photo} = state;
  const showingResult = phase === "result" && Boolean(photo);
  activePhase = phase;
  kiosk.dataset.phase = phase;
  let summary = summaries[phase];
  if (phase === "countdown") summary = shot + "번째 컷을 준비하세요. " + state.countdown + "초";
  if (phase === "capturing") summary = shot + "번째 컷을 찍고 있어요.";
  if (phase === "error") summary = state.error;
  if (byId("summary").textContent !== summary) byId("summary").textContent = summary;
  byId("theme").textContent = state.theme === "mono" ? "모노 흑백" : "크림 컬러";
  byId("distance").textContent = distance === null ? "—" : distance.toFixed(1) + " cm";

  const savedShots = ["result", "composing"].includes(phase) ? shots.length : Math.max(0, shot - 1);
  byId("progress-label").textContent = savedShots + " / " + shots.length;
  shots.forEach((tile, index) => {
    tile.classList.toggle("is-done", index < savedShots);
    tile.classList.toggle("is-current", ["countdown", "capturing"].includes(phase) && index === shot - 1);
  });

  countdown.hidden = phase !== "countdown" && phase !== "capturing";
  countdown.textContent = phase === "capturing" ? "찰칵" : (state.countdown ?? "");
  finalPhoto.hidden = !showingResult;
  byId("result-actions").hidden = !showingResult;
  if (photo !== activePhoto) {
    activePhoto = photo;
    if (showingResult) {
      finalPhoto.src = state.image_url;
      byId("download").href = state.download_url;
      byId("result-link").href = state.result_url;
      byId("qr").hidden = !state.qr_url;
      byId("qr-label").hidden = !state.qr_url;
      if (state.qr_url) byId("qr").src = state.qr_url;
    } else {
      finalPhoto.removeAttribute("src");
      byId("qr").removeAttribute("src");
    }
  }
  showPreview();
  const gpioHint = byId("gpio-hint");
  if (gpioHint) {
    gpioHint.textContent = ["result", "error"].includes(phase)
      ? "버튼 2 다시 찍기"
      : phase === "idle" ? "센서가 반응하지 않으면 버튼 2로 준비하세요."
      : "버튼 1 프레임 선택 · 버튼 2 촬영 시작";
  }
  enableButtons(phase);
}

function showPreview() {
  const cameraVisible = ["ready", "countdown", "capturing"].includes(activePhase);
  preview.hidden = !cameraVisible || !previewUrl;
  standby.hidden = !preview.hidden || activePhase === "result";
  byId("standby-text").textContent = activePhase === "idle"
    ? "카메라 앞에 서 주세요"
    : activePhase === "composing" ? "사진 합성 중" : "카메라 연결 대기 중";
}

async function pollStatus() {
  try {
    const response = await fetch("/api/status", {cache: "no-store"});
    if (!response.ok) throw new Error("Booth unavailable");
    update(await response.json());
  } catch {
    activePhase = null;
    finalPhoto.hidden = true;
    byId("result-actions").hidden = true;
    byId("summary").textContent = "부스와 연결을 확인하고 있어요.";
    enableButtons(null);
    showPreview();
  } finally {
    window.setTimeout(pollStatus, 220);
  }
}

async function pollPreview() {
  try {
    if (["ready", "countdown", "capturing"].includes(activePhase) && !document.hidden) {
      const response = await fetch("/preview.jpg", {cache: "no-store"});
      if (!response.ok) throw new Error("Camera unavailable");
      const previous = previewUrl;
      previewUrl = URL.createObjectURL(await response.blob());
      preview.src = previewUrl;
      if (previous) URL.revokeObjectURL(previous);
    } else if (previewUrl) {
      preview.removeAttribute("src");
      URL.revokeObjectURL(previewUrl);
      previewUrl = null;
    }
  } catch {
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    previewUrl = null;
    preview.removeAttribute("src");
  } finally {
    showPreview();
    window.setTimeout(pollPreview, 165);
  }
}

for (const button of buttons) {
  button.addEventListener("click", async () => {
    if (requestInFlight) return;
    requestInFlight = true;
    enableButtons(activePhase);
    try {
      const response = await fetch("/api/action/" + button.dataset.action, {
        method: "POST", headers: {"Content-Type": "application/json"}, body: "{}",
      });
      if (!response.ok && response.status !== 409) throw new Error("Action failed");
    } catch {
      byId("summary").textContent = "요청을 보내지 못했어요. 연결을 확인해 주세요.";
    } finally {
      requestInFlight = false;
      enableButtons(activePhase);
    }
  });
}

pollStatus();
pollPreview();
