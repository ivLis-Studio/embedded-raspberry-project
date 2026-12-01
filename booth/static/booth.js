"use strict";

const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];
const config = JSON.parse($("#kiosk-config").textContent);
const stage = $("#stage");
const filterStyles = {
  none: ["원본", "none"],
  soft: ["뽀얀", "brightness(1.1) contrast(.92) saturate(.9)"],
  film: ["필름", "sepia(.22) saturate(1.15) contrast(1.05) brightness(1.02)"],
  vivid: ["선명", "saturate(1.45) contrast(1.12)"],
  fade: ["빈티지", "sepia(.45) saturate(.75) contrast(.9) brightness(1.06)"],
  mono: ["흑백", "grayscale(1) contrast(1.15)"],
};
const colorNames = ["블랙", "화이트", "라일락"];
const phases = {
  idle: config.wakeOnPerson ? "standby" : "home",
  ready: "home", frame: "frame", color: "color", intro: "shoot",
  countdown: "shoot", capturing: "shoot", select: "select", edit: "edit",
  composing: "edit", result: "result", error: "error",
};
const stepOf = {frame: 0, color: 0, shoot: 1, select: 2, edit: 3, result: 4};
let screen = null;
let session = null;
let previous = {};
let toastTimer;
let attractTimer;
let printTimer;
let previewUrl;
let previewAvailableAt = -Infinity;
let previewGeometry;

function fit() {
  const scale = Math.min(innerWidth / 1920, innerHeight / 1080);
  stage.style.transform = `translate(-50%,-50%) scale(${scale})`;
}

function toast(message) {
  const banner = $("#toast");
  banner.textContent = message;
  banner.classList.add("on");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => banner.classList.remove("on"), 2500);
}

function startAttract() {
  const cells = $$(".home-strip .c");
  let tick = 0;
  attractTimer = setInterval(() => {
    if (tick < cells.length) {
      const cell = cells[tick];
      cell.classList.add("dev", "flash");
      setTimeout(() => cell.classList.remove("flash"), 260);
    }
    if (tick === 9) cells.forEach(cell => cell.classList.remove("dev"));
    tick = (tick + 1) % 11;
  }, 800);
}

function show(name) {
  if (screen === name) return;
  clearInterval(attractTimer);
  if (screen === "shoot") clearPreview();
  screen = name;
  $$(".screen").forEach(section => {
    const active = section.id === "s-" + name;
    section.classList.toggle("on", active);
    section.inert = !active;
  });
  $("#rail").classList.toggle("hide", ["standby", "home", "shoot", "error"].includes(name));
  document.body.classList.toggle("standby", name === "standby");
  document.body.classList.toggle("dark", name === "shoot");
  const step = stepOf[name];
  $$(".steps li").forEach((item, index) => {
    item.classList.toggle("done", index < step);
    item.classList.toggle("now", index === step);
  });
  if (name === "home") startAttract();
}

function renderTimer(state) {
  const timer = $("#timer");
  const isResult = state.phase === "result";
  timer.classList.toggle("timer-in-result", isResult);
  timer.hidden = state.remaining === null;
  if (timer.hidden) return;
  if (isResult) {
    if (previous.phase !== "result" || previous.remaining !== state.remaining) {
      $("#result-seconds").textContent = state.remaining;
      $("#result-timer").classList.toggle("low", state.remaining <= 5);
    }
    return;
  }
  $("#timer-num").textContent = state.remaining;
  $("#timer-bar").style.strokeDashoffset = 2 * Math.PI * 28 *
    (1 - state.remaining / state.duration);
  timer.classList.toggle("low", state.remaining <= 10);
}

function setPhoto(img, index, key = "none") {
  if (index === null || index === undefined) {
    img.hidden = true;
    img.removeAttribute("src");
    return;
  }
  const url = "/api/session/" + session + "/shot/" + index + ".jpg";
  if (img.getAttribute("src") !== url) img.src = url;
  img.hidden = false;
  img.style.filter = filterStyles[key][1];
}

function makeFrame(spec, scale, color, photos = [], filter = "none") {
  const frame = document.createElement("div");
  frame.className = "fr";
  frame.style.width = spec.width * scale + "px";
  frame.style.height = spec.height * scale + "px";
  setFrameColor(frame, color);
  spec.cells.forEach(([x, y, width, height], index) => {
    const cell = document.createElement("div");
    cell.className = "cell";
    cell.style.cssText = `left:${x * scale}px;top:${y * scale}px;width:${width * scale}px;height:${height * scale}px`;
    if (index < photos.length) {
      const img = document.createElement("img");
      img.alt = (index + 1) + "번 칸";
      setPhoto(img, photos[index], filter);
      cell.append(img);
    }
    frame.appendChild(cell);
  });
  for (const [label, offset, font, className] of [
    ["Four Frame", spec.baseline, spec.logo, "fr-logo"],
    [new Date().toLocaleDateString("sv-SE").replaceAll("-", "."), spec.baseline + spec.date * 1.8, spec.date, "fr-date"],
  ]) {
    const text = document.createElement("div");
    text.className = className;
    text.style.cssText = `left:${spec.pad * scale}px;top:${(offset - font * .8) * scale}px;font-size:${font * scale}px`;
    text.textContent = label;
    frame.appendChild(text);
  }
  return frame;
}

function setFrameColor(frame, color) {
  frame.style.setProperty("--fc", color);
  frame.style.setProperty("--on", color === "#000000" ? "#ffffff" : "#000000");
}

function renderFrameCards() {
  $$(".float-card").forEach(card => {
    const spec = config.layouts[card.dataset.input];
    $(".float-body", card).replaceChildren(makeFrame(spec, 500 / spec.height, config.colors[0]));
  });
}

function renderColorCards(state) {
  const spec = config.layouts[state.frame];
  $("#color-cards").replaceChildren(...config.colors.map((color, index) => {
    const card = document.createElement("div");
    card.className = "color-card";
    card.dataset.input = "color-" + index;
    const label = document.createElement("span");
    label.textContent = colorNames[index];
    card.append(makeFrame(spec, 440 / spec.height, color), label);
    return card;
  }));
}

function renderShoot(state) {
  const intro = state.phase === "intro";
  const entering = previous.phase !== "intro" && intro;
  $("#shot-now").textContent = state.shot || 1;
  $("#hud-tip").textContent = state.orientation === "portrait"
    ? "밝은 영역 안에 들어와 주세요" : "화면 안에 들어와 주세요";
  $("#intro").classList.toggle("off", !intro);
  if (intro) $("#intro-num").textContent = state.countdown;
  if (entering) {
    const bar = $("#intro-bar");
    bar.style.animation = "none";
    void bar.offsetWidth;
    bar.style.animation = `drain ${state.countdown}s linear forwards`;
  }
  const countdown = $("#count");
  const count = state.phase === "countdown" ? String(state.countdown) : "";
  if (countdown.dataset.value !== count) {
    countdown.dataset.value = count;
    countdown.innerHTML = count ? `<svg viewBox="0 0 520 520" aria-hidden="true"><circle cx="260" cy="260" r="240"/></svg><span>${count}</span>` : "";
  }
  if (state.phase === "capturing" && previous.phase !== "capturing") {
    const flash = $("#flash");
    flash.classList.remove("go");
    void flash.offsetWidth;
    flash.classList.add("go");
  }
  $$("#film li").forEach((item, index) => {
    const recorded = index < state.captured;
    setPhoto($("img", item), recorded ? index : null);
    item.classList.toggle("now", !recorded && index === (state.shot || 1) - 1);
    $("span", item).hidden = recorded;
  });
}

function renderSelection(state) {
  $$("#shot-grid .shot").forEach((item, index) => {
    const rank = state.selected.indexOf(index);
    setPhoto($("img", item), index);
    item.classList.toggle("picked", rank >= 0);
    $(".badge", item).textContent = rank + 1;
  });
  $("#tally b").textContent = state.selected.length;
}

function prepareEdit(state) {
  const spec = config.layouts[state.frame];
  const scale = Math.min(858 / spec.height, 720 / spec.width);
  $("#edit-frame").replaceChildren(makeFrame(spec, scale, state.color, state.selected, state.filter));
  $("#filters").innerHTML = config.filters.map(key =>
    `<div class="filter" data-input="filter-${key}"><span class="ft"><img alt=""></span><span class="fn">${filterStyles[key][0]}</span></div>`
  ).join("");
  $$(".filter").forEach(item => {
    setPhoto($("img", item), state.selected[0], item.dataset.input.slice(7));
  });
}

function renderEdit(state) {
  $("#edit-title").textContent = state.phase === "edit" ? "필터를 골라주세요" : "사진을 합치고 있어요";
  $$("#edit-frame .cell img").forEach(img => { img.style.filter = filterStyles[state.filter][1]; });
  $$(".filter").forEach(item => item.classList.toggle("on", item.dataset.input === "filter-" + state.filter));
}

function renderResult(state) {
  const spec = config.layouts[state.frame];
  const printer = $("#printer");
  printer.style.setProperty("--pw", Math.round(spec.width * 860 / spec.height) + "px");
  printer.style.setProperty("--ph", "860px");
  const paper = $("#paper");
  const status = $("#print-status");
  const image = $("#final-img");
  const qr = $("#qr-big");
  paper.classList.remove("printing");
  status.classList.remove("run", "done");
  $("#print-text").textContent = "사진을 보여드리고 있어요";
  $("#share-hint").hidden = $("#qr-wrap").hidden = !state.qr_url;
  if (state.qr_url) qr.src = state.qr_url;
  else qr.removeAttribute("src");

  clearTimeout(printTimer);
  const resultSession = state.session;
  image.onload = () => {
    if (screen !== "result" || resultSession !== session) return;
    paper.classList.add("printing");
    status.classList.add("run");
    printTimer = setTimeout(() => {
      if (screen !== "result" || resultSession !== session) return;
      status.classList.replace("run", "done");
      $("#print-text").textContent = "사진이 준비됐어요";
    }, 4100);
  };
  image.src = state.image_url;
}

function renderControls(state, name) {
  const controls = $("#gpio-controls");
  controls.hidden = ["standby", "shoot", "result"].includes(name) || state.phase === "composing";
  controls.classList.toggle("confirm-only", name === "home" || name === "error");
  let instruction = "① + ② 확인";
  if (name === "select") {
    instruction = "① + ② 사진 선택";
  } else if (state.phase === "edit") {
    instruction = "① + ② 필터 확정";
  }
  $("#gpio-instruction").textContent = instruction;
}

function render(state) {
  const name = phases[state.phase];
  const entered = screen !== name || session !== state.session;
  session = state.session;
  show(name);
  renderTimer(state);
  renderControls(state, name);
  if (name === "frame" && entered) renderFrameCards();
  if (name === "color" && entered) renderColorCards(state);
  if (name === "shoot") renderShoot(state);
  if (name === "select") renderSelection(state);
  if (name === "edit") {
    if (entered) prepareEdit(state);
    renderEdit(state);
  }
  if (name === "result" && entered) renderResult(state);
  if (name === "error") $("#error-text").textContent = state.error;
  $$("#s-" + name + " [data-input]").forEach(item => {
    item.classList.toggle("is-focused", item.dataset.input === state.focus);
  });
  if (state.notice && state.notice !== previous.notice) toast(state.notice);
  previous = state;
}

function clearPreview() {
  $("#video").hidden = true;
  $("#video").removeAttribute("src");
  $("#nocam").hidden = false;
  if (previewUrl) URL.revokeObjectURL(previewUrl);
  previewUrl = null;
  previewAvailableAt = -Infinity;
}

function fitCamera(width, height, frame) {
  const geometry = width + "/" + height + "/" + frame;
  if (geometry === previewGeometry) return;
  previewGeometry = geometry;
  const [rw, rh] = config.layouts[frame].ratio;
  const usable = Math.floor(Math.min(width / rw, height / rh));
  const scale = Math.min(1920 / width, 1080 / height);
  const view = $("#camera-view");
  view.style.width = width * scale + "px";
  view.style.height = height * scale + "px";
  view.style.setProperty("--crop-side", (width - usable * rw) / width * 50 + "%");
  view.style.setProperty("--crop-top", (height - usable * rh) / height * 50 + "%");
}

async function pollPreview() {
  const started = performance.now();
  let nextUrl;
  const current = session;
  try {
    if (screen !== "shoot" || document.hidden) return;
    const response = await fetch("/preview.jpg", {cache: "no-store", signal: AbortSignal.timeout(2000)});
    if (!response.ok) throw new Error("Camera preview unavailable");
    nextUrl = URL.createObjectURL(await response.blob());
    const sample = new Image();
    sample.src = nextUrl;
    await sample.decode();
    if (screen !== "shoot" || current !== session) return;

    const video = $("#video");
    fitCamera(sample.naturalWidth, sample.naturalHeight, previous.frame);
    video.src = nextUrl;
    video.hidden = false;
    $("#nocam").hidden = true;
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    previewUrl = nextUrl;
    nextUrl = null;
    previewAvailableAt = performance.now();
  } catch {
    if (screen === "shoot" && performance.now() - previewAvailableAt > 1500) clearPreview();
  } finally {
    if (nextUrl) URL.revokeObjectURL(nextUrl);
    setTimeout(pollPreview, screen === "shoot" ? Math.max(0, 90 - (performance.now() - started)) : 220);
  }
}

async function pollStatus() {
  try {
    if (document.hidden) return;
    const response = await fetch("/api/status", {cache: "no-store", signal: AbortSignal.timeout(2000)});
    if (!response.ok) throw new Error("Booth unavailable");
    render(await response.json());
  } catch {
    if (!$("#toast").classList.contains("on")) toast("포토부스와 다시 연결하고 있어요.");
  } finally {
    setTimeout(pollStatus, screen === "shoot" ? 100 : 140);
  }
}

if (new URLSearchParams(location.search).has("kiosk")) document.body.classList.add("kiosk");
fit();
addEventListener("resize", fit);
show(phases.idle);
pollStatus();
pollPreview();
