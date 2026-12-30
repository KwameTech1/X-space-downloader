/* X Spaces Downloader — frontend logic */

let ws = null;
let mode = "space";
let selectedFile = null;
let transcribeEnabled = false;
let spaceTranscribePref = false;

document.addEventListener("DOMContentLoaded", () => {
  const chk = document.getElementById("transcribe-chk");
  chk.addEventListener("change", () => {
    transcribeEnabled = chk.checked;
    if (mode === "space") spaceTranscribePref = chk.checked;
    syncTranscribeOpts();
    syncInfoBanner();
  });

  document.getElementById("url-input").addEventListener("keydown", (e) => {
    if (e.key === "Enter") startDownload();
  });
  document.getElementById("download-btn").addEventListener("click", startDownload);
  document.getElementById("upload-btn").addEventListener("click", startUpload);
  document.getElementById("tab-space").addEventListener("click", () => setMode("space"));
  document.getElementById("tab-upload").addEventListener("click", () => setMode("upload"));

  const fileInput = document.getElementById("file-input");
  fileInput.addEventListener("change", () => {
    setSelectedFile(fileInput.files[0] || null);
  });

  const dropzone = document.getElementById("dropzone");
  ["dragenter", "dragover"].forEach((evt) => {
    dropzone.addEventListener(evt, (e) => {
      e.preventDefault();
      dropzone.classList.add("dragover");
    });
  });
  ["dragleave", "drop"].forEach((evt) => {
    dropzone.addEventListener(evt, (e) => {
      e.preventDefault();
      dropzone.classList.remove("dragover");
    });
  });
  dropzone.addEventListener("drop", (e) => {
    const file = e.dataTransfer.files[0];
    if (file) {
      fileInput.files = e.dataTransfer.files;
      setSelectedFile(file);
    }
  });

  fetch("/api/config")
    .then((r) => r.json())
    .then((cfg) => {
      const notes = [];
      if (!cfg.whisper) notes.push("Install faster-whisper to enable transcription.");
      if (!cfg.anthropic) notes.push("Set ANTHROPIC_API_KEY to enable Claude cleaning and summaries.");
      if (cfg.demo_mode) notes.push("Demo mode is on: Whisper models and concurrent jobs are limited.");
      window.__cfgNotes = notes;
      syncInfoBanner();
    })
    .catch(() => {});
});

function setMode(next) {
  mode = next;
  const spaceTab = document.getElementById("tab-space");
  const uploadTab = document.getElementById("tab-upload");
  spaceTab.classList.toggle("active", mode === "space");
  uploadTab.classList.toggle("active", mode === "upload");
  spaceTab.setAttribute("aria-selected", mode === "space");
  uploadTab.setAttribute("aria-selected", mode === "upload");
  document.getElementById("panel-space").classList.toggle("hidden", mode !== "space");
  document.getElementById("panel-upload").classList.toggle("hidden", mode !== "upload");
  document.getElementById("transcribe-toggle-wrap").classList.toggle("hidden", mode === "upload");
  if (mode === "upload") {
    transcribeEnabled = true;
    document.getElementById("transcribe-chk").checked = true;
  } else {
    document.getElementById("transcribe-chk").checked = spaceTranscribePref;
    transcribeEnabled = spaceTranscribePref;
  }
  syncTranscribeOpts();
  syncInfoBanner();
  clearError();
  hideProgressCard();
}

function syncTranscribeOpts() {
  const show = mode === "upload" || document.getElementById("transcribe-chk").checked;
  document.getElementById("transcribe-opts").classList.toggle("hidden", !show);
}

function setSelectedFile(file) {
  selectedFile = file;
  document.getElementById("upload-btn").disabled = !file;
  document.getElementById("dropzone-title").textContent = file ? file.name : "Drop an audio file here";
  document.getElementById("dropzone-sub").textContent = file
    ? `${(file.size / 1_000_000).toFixed(1)} MB`
    : "or click to browse · MP3, M4A, WAV, AAC, OGG, FLAC, WEBM";
}

function startDownload() {
  const url = document.getElementById("url-input").value.trim();
  const transcribe = document.getElementById("transcribe-chk").checked;
  const transcribeModel = document.getElementById("model-select").value;
  const language = document.getElementById("language-input").value.trim() || null;

  clearError();
  if (!url) { showError("Please enter a Space URL."); return; }
  if (!/x\.com\/i\/spaces\/|twitter\.com\/i\/spaces\//.test(url) && !/^[A-Za-z0-9]{10,30}$/.test(url)) {
    showError("Please enter a valid X / Twitter Space URL.");
    return;
  }

  transcribeEnabled = transcribe;
  setBusy(true);
  fetch("/api/download", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ url, transcribe, transcribe_model: transcribeModel, language }),
  })
    .then(parseJson)
    .then(({ job_id }) => {
      beginJob("Downloading Space");
      openWebSocket(job_id);
    })
    .catch((err) => {
      showError(err.message);
      hideProgressCard();
      setBusy(false);
    });
}

function startUpload() {
  if (!selectedFile) { showError("Choose an audio file to upload."); return; }
  clearError();
  transcribeEnabled = true;
  setBusy(true);

  const body = new FormData();
  body.append("file", selectedFile);
  body.append("transcribe_model", document.getElementById("model-select").value);
  const language = document.getElementById("language-input").value.trim();
  if (language) body.append("language", language);

  fetch("/api/upload", { method: "POST", body })
    .then(parseJson)
    .then(({ job_id }) => {
      beginJob("Transcribing upload");
      openWebSocket(job_id);
    })
    .catch((err) => {
      showError(err.message);
      hideProgressCard();
      setBusy(false);
    });
}

async function parseJson(response) {
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = data.detail;
    const message = Array.isArray(detail)
      ? detail.map((item) => item.msg || JSON.stringify(item)).join(" ")
      : (detail || "Server error");
    throw new Error(message);
  }
  return data;
}

function beginJob(label) {
  setBusy(true);
  document.getElementById("progress-card").classList.remove("hidden");
  document.getElementById("job-source").textContent = label;
  document.getElementById("job-id").textContent = "";
  resetProgress();
}

function openWebSocket(jobId) {
  document.getElementById("job-id").textContent = jobId;
  const proto = location.protocol === "https:" ? "wss" : "ws";
  ws = new WebSocket(`${proto}://${location.host}/ws/${jobId}`);
  ws.onmessage = (e) => handleEvent(JSON.parse(e.data));
  ws.onerror = () => {
    showError("WebSocket connection lost. Refresh and try again.");
    setBusy(false);
  };
}

function handleEvent(msg) {
  switch (msg.type) {
    case "ping":
      break;
    case "log":
      addLog(msg.data);
      break;
    case "stage":
      setStage(msg.data.id === "playlist" ? "download" : msg.data.id);
      setProgress(currentPct(), msg.data.label);
      break;
    case "metadata": {
      const m = msg.data;
      document.getElementById("meta-title").textContent = m.title || "—";
      document.getElementById("meta-host").textContent = m.host || "—";
      document.getElementById("meta-duration").textContent = m.duration || "—";
      document.getElementById("metadata-section").classList.remove("hidden");
      markStageDone("metadata");
      setProgress(12, "Metadata ready");
      break;
    }
    case "segments_total":
      setProgress(18, `Found ${msg.data} segments`);
      break;
    case "download_done": {
      const { downloaded, total } = msg.data;
      markStageDone("download");
      setProgress(62, `Downloaded ${downloaded} / ${total} segments`);
      break;
    }
    case "done": {
      const { filename, size_mb, url } = msg.data;
      markStageDone("merge");
      const pct = transcribeEnabled ? 72 : 100;
      setProgress(pct, transcribeEnabled ? "Audio ready — transcribing…" : "Complete", !transcribeEnabled);
      addLog(`Audio ready: ${filename} (${size_mb} MB)`, "ok");
      addFileRow("audio", "Audio", filename, url, `${size_mb} MB`);
      document.getElementById("done-section").classList.remove("hidden");
      break;
    }
    case "transcribe_start":
      setStage("transcribe");
      setProgress(78, "Transcribing with Whisper…");
      break;
    case "transcript_done": {
      const { filename, url } = msg.data;
      markStageDone("transcribe");
      setProgress(86, "Transcript ready");
      addLog(`Transcript: ${filename}`, "ok");
      addFileRow("transcript", "Transcript", filename, url, "TXT");
      document.getElementById("done-section").classList.remove("hidden");
      break;
    }
    case "clean_done": {
      const { filename, url } = msg.data;
      setStage("summarise");
      setProgress(93, "Generating summary…");
      addLog(`Clean transcript: ${filename}`, "ok");
      addFileRow("clean", "Clean", filename, url, "TXT");
      break;
    }
    case "summary_done": {
      const { filename, url } = msg.data;
      markStageDone("summarise");
      addLog(`Summary: ${filename}`, "ok");
      addFileRow("summary", "Summary", filename, url, "TXT");
      break;
    }
    case "pipeline_complete":
      setProgress(100, "Complete", true);
      ["metadata", "download", "merge", "transcribe", "summarise"].forEach(markStageDone);
      setBusy(false);
      break;
    case "error":
      addLog("Error: " + msg.data, "error");
      showError(msg.data);
      setBusy(false);
      failProgress();
      break;
  }
}

function currentPct() {
  return parseInt(document.getElementById("progress-pct").textContent, 10) || 0;
}

function setStage(id) {
  document.querySelectorAll("#stage-list li").forEach((el) => {
    el.classList.toggle("active", el.dataset.stage === id);
  });
}

function markStageDone(id) {
  const el = document.querySelector(`#stage-list li[data-stage="${id}"]`);
  if (el) {
    el.classList.remove("active");
    el.classList.add("done");
  }
}

function setProgress(pct, label, done = false) {
  const fill = document.getElementById("progress-fill");
  fill.style.width = pct + "%";
  fill.classList.toggle("done", done);
  fill.classList.remove("failed");
  document.getElementById("progress-pct").textContent = pct + "%";
  document.getElementById("progress-label").textContent = label;
  document.getElementById("progress-bar").setAttribute("aria-valuenow", String(pct));
}

function failProgress() {
  const fill = document.getElementById("progress-fill");
  fill.classList.add("failed");
  fill.classList.remove("done");
  fill.style.width = "100%";
  document.getElementById("progress-label").textContent = "Failed";
  document.getElementById("progress-pct").textContent = "";
  document.getElementById("progress-bar").setAttribute("aria-valuenow", "0");
  document.querySelectorAll("#stage-list li.active").forEach((el) => {
    el.classList.remove("active");
    el.classList.add("failed");
  });
}

function addFileRow(type, label, filename, url, meta) {
  const container = document.getElementById("output-files");
  const row = document.createElement("div");
  row.className = "file-row";
  row.innerHTML = `
    <span class="file-tag ${type}">${label}</span>
    <a href="${url}" class="btn-download" download="${filename}">Download</a>
    <span class="file-meta">${filename} · ${meta}</span>`;
  container.appendChild(row);
}

function addLog(text, cls = "") {
  const log = document.getElementById("log");
  const p = document.createElement("p");
  if (cls) p.className = cls;
  p.textContent = "› " + text;
  log.appendChild(p);
  log.scrollTop = log.scrollHeight;
}

function resetProgress() {
  document.getElementById("metadata-section").classList.add("hidden");
  document.getElementById("done-section").classList.add("hidden");
  document.getElementById("output-files").innerHTML = "";
  document.getElementById("log").innerHTML = "";
  document.querySelectorAll("#stage-list li").forEach((el) => el.classList.remove("active", "done", "failed"));
  setProgress(4, "Starting…");
}

function showError(msg) {
  const el = document.getElementById("error-banner");
  el.textContent = msg;
  el.classList.remove("hidden");
}

function hideProgressCard() {
  document.getElementById("progress-card").classList.add("hidden");
}

function syncInfoBanner() {
  const notes = window.__cfgNotes || [];
  const relevant = mode === "upload" || document.getElementById("transcribe-chk").checked;
  if (relevant && notes.length) showInfo(notes.join(" "));
  else document.getElementById("info-banner").classList.add("hidden");
}

function showInfo(msg) {
  const el = document.getElementById("info-banner");
  el.textContent = msg;
  el.classList.remove("hidden");
}

function clearError() {
  document.getElementById("error-banner").classList.add("hidden");
}

function setBusy(disabled) {
  document.getElementById("download-btn").disabled = disabled;
  document.getElementById("upload-btn").disabled = disabled || !selectedFile;
}
