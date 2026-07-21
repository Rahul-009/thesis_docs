// Frontend logic for the pipeline demo. Every turn - whether typed or
// recorded - is funneled through sendTurn() below. That's deliberate: a
// future swap to a rosbridge websocket (real ROS2 /voice_transcript /
// vlm_response topics, see final_book ch3 S7.2) only needs to replace this
// one function, not the DOM-rendering or mic-recording code around it.

const sceneSelect = document.getElementById("scene-select");
const scenePreview = document.getElementById("scene-preview");
const textInput = document.getElementById("text-input");
const sendBtn = document.getElementById("send-btn");
const recordBtn = document.getElementById("record-btn");
const recordStatus = document.getElementById("record-status");
const outputEmpty = document.getElementById("output-empty");
const outputContent = document.getElementById("output-content");
const outputError = document.getElementById("output-error");
const historyList = document.getElementById("history-list");

let mediaRecorder = null;
let recordedChunks = [];

async function sendTurn(formData) {
  const resp = await fetch("/api/turn", { method: "POST", body: formData });
  const data = await resp.json();
  return { ok: resp.ok, data };
}

async function loadScenes() {
  const resp = await fetch("/api/images");
  const { images, default: def } = await resp.json();
  sceneSelect.innerHTML = "";
  for (const name of images) {
    const opt = document.createElement("option");
    opt.value = name;
    opt.textContent = name;
    sceneSelect.appendChild(opt);
  }
  if (def) sceneSelect.value = def;
  updatePreview();
}

function updatePreview() {
  scenePreview.src = `/images/${sceneSelect.value}`;
}

function setBusy(busy) {
  sendBtn.disabled = busy;
  recordBtn.disabled = busy;
  sendBtn.textContent = busy ? "Working..." : "Send";
}

function renderResult(data) {
  outputEmpty.hidden = true;
  outputError.hidden = true;

  if (data.error) {
    outputContent.hidden = true;
    outputError.hidden = false;
    outputError.textContent = data.error;
    return;
  }

  outputContent.hidden = false;

  const recognizedField = document.getElementById("field-recognized");
  if (data.recognized_text) {
    recognizedField.hidden = false;
    document.getElementById("val-recognized").textContent = data.recognized_text;
  } else {
    recognizedField.hidden = true;
  }

  document.getElementById("val-router").textContent = JSON.stringify(data.router, null, 2);

  const vlmField = document.getElementById("field-vlm");
  if (data.vlm_answer) {
    vlmField.hidden = false;
    document.getElementById("val-vlm").textContent = data.vlm_answer;
  } else {
    vlmField.hidden = true;
  }

  document.getElementById("val-response").textContent = data.response_text;
  const audioEl = document.getElementById("response-audio");
  audioEl.src = data.response_audio_url + "?t=" + Date.now();
  audioEl.play().catch(() => {}); // autoplay can be blocked before first user gesture; controls remain usable

  const parts = [];
  if (data.stt_latency_s != null) parts.push(`STT ${data.stt_latency_s}s`);
  parts.push(`router ${data.router_latency_s}s`);
  if (data.vlm_latency_s != null) parts.push(`VLM ${data.vlm_latency_s}s`);
  parts.push(`TTS ${data.tts_latency_s}s`);
  parts.push(`total ${data.total_latency_s}s`);
  document.getElementById("val-latency").textContent = parts.join("  |  ");
}

function addToHistory(inputLabel, data) {
  const card = document.createElement("div");
  card.className = "history-card";
  const summary = data.error
    ? `ERROR: ${data.error}`
    : `${data.router?.intent ?? "?"} -> ${data.response_text}`;
  card.innerHTML = `<div class="history-input">${inputLabel}</div><div class="history-summary">${summary}</div>`;
  historyList.prepend(card);
}

sendBtn.addEventListener("click", async () => {
  const text = textInput.value.trim();
  if (!text) return;
  setBusy(true);
  try {
    const fd = new FormData();
    fd.append("mode", "text");
    fd.append("text", text);
    fd.append("image", sceneSelect.value);
    const { data } = await sendTurn(fd);
    renderResult(data);
    addToHistory(`"${text}"`, data);
  } finally {
    setBusy(false);
  }
});

textInput.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    sendBtn.click();
  }
});

recordBtn.addEventListener("click", async () => {
  if (mediaRecorder && mediaRecorder.state === "recording") {
    mediaRecorder.stop();
    return;
  }
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    recordedChunks = [];
    mediaRecorder = new MediaRecorder(stream);
    mediaRecorder.ondataavailable = (e) => recordedChunks.push(e.data);
    mediaRecorder.onstop = async () => {
      stream.getTracks().forEach((t) => t.stop());
      recordBtn.textContent = "\u{1F3A4} Record";
      recordStatus.textContent = "";
      setBusy(true);
      try {
        const blob = new Blob(recordedChunks, { type: "audio/webm" });
        const fd = new FormData();
        fd.append("mode", "voice");
        fd.append("audio", blob, "input.webm");
        fd.append("image", sceneSelect.value);
        const { data } = await sendTurn(fd);
        renderResult(data);
        addToHistory(`(voice) ${data.recognized_text ?? ""}`, data);
      } finally {
        setBusy(false);
      }
    };
    mediaRecorder.start();
    recordBtn.textContent = "⏹ Stop";
    recordStatus.textContent = "Recording...";
  } catch (err) {
    recordStatus.textContent = `Mic error: ${err.message}`;
  }
});

sceneSelect.addEventListener("change", updatePreview);

loadScenes();
