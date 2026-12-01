const byId = (id) => document.getElementById(id);
const preview = byId("test-preview");
const frame = byId("test-frame");
const sampleView = byId("test-sample");
const waiting = byId("test-wait");
const empty = byId("test-empty");
const detections = byId("test-detections");
const phases = {
  idle: "대기", ready: "시작 대기", frame: "프레임 선택", color: "프레임 색 선택", intro: "촬영 준비",
  countdown: "카운트다운", capturing: "촬영 중", select: "사진 고르기", edit: "필터 선택",
  composing: "합성 중", result: "촬영 완료", error: "오류",
};
let lastId = null;
let previewUrl = null;
let lastPreviewAt = -Infinity;

function clearSample(message) {
  lastId = null;
  sampleView.hidden = true;
  frame.removeAttribute("src");
  empty.hidden = false;
  empty.textContent = message;
  detections.replaceChildren();
  byId("test-latency").textContent = "—";
}

function showSample(sample) {
  lastId = sample.id;
  frame.src = "data:image/jpeg;base64," + sample.jpeg;
  sampleView.hidden = false;
  byId("test-latency").textContent = sample.latency_ms + " ms";
  empty.hidden = sample.detections.length > 0;
  empty.textContent = "인식된 물체가 없어요.";
  detections.replaceChildren(...sample.detections.map(({label, score}) => {
    const row = document.createElement("li");
    const title = document.createElement("span");
    const confidence = document.createElement("strong");
    title.textContent = label;
    confidence.textContent = Math.round(score * 100) + "%";
    row.append(title, confidence);
    return row;
  }));
}

async function pollPreview() {
  const started = performance.now();
  let nextUrl = null;
  try {
    if (document.hidden) return;
    const response = await fetch("/preview.jpg", {
      cache: "no-store", signal: AbortSignal.timeout(2000),
    });
    if (!response.ok) throw new Error("Camera preview unavailable");
    nextUrl = URL.createObjectURL(await response.blob());
    const image = new Image();
    image.src = nextUrl;
    await image.decode();
    const previous = previewUrl;
    preview.src = nextUrl;
    previewUrl = nextUrl;
    nextUrl = null;
    if (previous) URL.revokeObjectURL(previous);
    preview.hidden = false;
    waiting.hidden = true;
    lastPreviewAt = performance.now();
  } catch {
    if (performance.now() - lastPreviewAt > 1500) {
      preview.hidden = true;
      preview.removeAttribute("src");
      if (previewUrl) URL.revokeObjectURL(previewUrl);
      previewUrl = null;
      waiting.textContent = "카메라 영상을 기다리는 중이에요.";
      waiting.hidden = false;
    }
  } finally {
    if (nextUrl) URL.revokeObjectURL(nextUrl);
    const delay = document.hidden ? 450 : Math.max(0, 90 - (performance.now() - started));
    window.setTimeout(pollPreview, delay);
  }
}

async function pollDetections() {
  try {
    if (document.hidden) return;
    const path = lastId === null ? "/api/test" : "/api/test?after=" + lastId;
    const response = await fetch(path, {cache: "no-store", signal: AbortSignal.timeout(2000)});
    if (!response.ok) throw new Error("Diagnostic page unavailable");
    const {sample, phase, person_present: present} = await response.json();
    byId("test-phase").textContent = phases[phase] ?? "—";
    byId("test-person").textContent = present === true ? "감지됨" : present === false ? "미감지" : "—";
    if (sample === null) clearSample("인식 결과를 기다리는 중이에요.");
    else if (sample.id !== lastId) showSample(sample);
  } catch {
    clearSample("부스와 연결을 확인하고 있어요.");
    byId("test-phase").textContent = "—";
    byId("test-person").textContent = "—";
  } finally {
    window.setTimeout(pollDetections, 450);
  }
}

pollPreview();
pollDetections();
