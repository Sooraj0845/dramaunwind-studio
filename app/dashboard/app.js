const tokenInput = document.getElementById("tokenInput");
tokenInput.value = localStorage.getItem("du_token") || "";
tokenInput.addEventListener("change", () => localStorage.setItem("du_token", tokenInput.value.trim()));

async function apiFetch(url, options = {}) {
  const headers = { ...(options.headers || {}) };
  const token = tokenInput.value.trim();
  if (token) headers["X-Dashboard-Token"] = token;
  if (options.body && !headers["Content-Type"]) headers["Content-Type"] = "application/json";
  const res = await fetch(url, { ...options, headers });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail || "API error");
  }
  return res.json();
}

let currentState = null;

function renderChannel(state) {
  const yt = state.youtube || {};
  const hw = state.hardware || {};
  const autoOn = Boolean(state.schedule?.automation_enabled);
  const badge = document.getElementById("autoBadge");
  badge.textContent = autoOn ? "Automation: RUNNING" : "Automation: PAUSED";
  badge.className = `badge ${autoOn ? "badge-on" : "badge-muted"}`;
  document.getElementById("toggleAutoBtn").textContent = autoOn ? "Stop Automation" : "Start Automation";

  const cards = [
    ["Channel", yt.channel_title || state.channel.name],
    ["YouTube OAuth", yt.authorized ? "Authorized" : (yt.secrets_present ? "Needs Sign-In" : "Client Secret Missing")],
    ["Subscribers / Views", yt.subscribers != null ? `${yt.subscribers} / ${yt.views}` : "Not Connected"],
    ["Strict ₹0 Guard", state.config.strict_zero_budget ? "ENABLED" : "OFF"],
    ["Free Disk Space", `${hw.output_drive_free_gb ?? "?"} GB`],
    ["CPU Cores", `${hw.cpu_cores ?? "?"}`],
  ];
  document.getElementById("channelSummary").innerHTML = cards
    .map(([k, v]) => `<div class="stat-box"><div class="stat-label">${k}</div><div class="stat-val">${v}</div></div>`)
    .join("");
}

function renderProviders(state) {
  const cfg = state.config || {};
  const rows = [
    ["Script Order", (cfg.script_provider_order || []).join(" → ")],
    ["Gemini Free Key", cfg.gemini_configured ? `Configured (${cfg.gemini_model})` : "Not Set (using Ollama/Offline)"],
    ["Local Ollama", `${cfg.ollama_model} @ ${cfg.ollama_base_url}`],
    ["TTS Order", (cfg.tts_provider_order || []).join(" → ")],
    ["Visual Order", (cfg.visual_provider_order || []).join(" → ")],
  ];
  for (const u of state.usage || []) {
    rows.push([`Quota (${u.provider})`, `${u.request_count} / ${u.daily_limit} today`]);
  }
  document.getElementById("providerInfo").innerHTML = rows
    .map(([k, v]) => `<div class="kv-item"><span>${k}</span><strong>${v}</strong></div>`)
    .join("");
}

function renderCalendar(state) {
  const sched = state.schedule || {};
  document.getElementById("schedTime").value = sched.publish_time_ist || "19:00";
  document.getElementById("schedTarget").value = sched.weekly_target || 8;
  document.getElementById("schedMinSec").value = sched.min_duration_sec || 35;
  document.getElementById("schedMaxSec").value = sched.max_duration_sec || 58;

  const upcoming = state.upcoming_calendar || [];
  document.getElementById("calendarGrid").innerHTML = upcoming
    .map(
      (slot) => `
      <div class="cal-slot">
        <strong>${slot.day}</strong> &middot; <span style="color:#f5d76e">${slot.category.toUpperCase()}</span><br/>
        <small>IST: ${slot.publish_at_ist.replace("T", " ").slice(0, 16)}</small>
      </div>`
    )
    .join("");
}

function renderJobs(state) {
  const tbody = document.getElementById("jobsTableBody");
  tbody.innerHTML = (state.jobs || [])
    .map(
      (j) => `
      <tr>
        <td><code>${j.job_uid}</code></td>
        <td>${j.category}</td>
        <td>${j.current_stage}</td>
        <td>${j.status}</td>
        <td>${(j.scheduled_publish_at || "").replace("T", " ").replace("Z", "")}</td>
        <td>${j.youtube_url ? `<a href="${j.youtube_url}" target="_blank">Open Short</a>` : (j.error_message ? `<small style="color:#ff8a8a">${j.error_message.slice(0, 60)}</small>` : "-")}</td>
        <td class="btn-group">
          <button class="btn btn-outline-sm" onclick="openPreview('${j.job_uid}')">Preview</button>
          ${j.status === "failed" ? `<button class="btn btn-gold-sm" onclick="retryJob(${j.id})">Retry</button>` : ""}
          ${j.status === "ready_for_upload" ? `<button class="btn btn-gold-sm" onclick="uploadJob(${j.id})">Upload</button>` : ""}
        </td>
      </tr>`
    )
    .join("");
}

function renderAnalyticsAndLogs(state) {
  const analytics = state.analytics || [];
  document.getElementById("analyticsList").innerHTML = analytics.length
    ? analytics.map((a) => `<div class="kv-item"><span>${a.youtube_video_id}</span><strong>${a.views} views &middot; ${a.likes} likes</strong></div>`).join("")
    : `<div class="kv-item"><span>No analytics captured yet</span><strong>Upload &amp; sync after publishing</strong></div>`;

  document.getElementById("logsBox").innerHTML = (state.logs || [])
    .map((l) => `<div class="log-line log-${l.level}">[${l.created_at.slice(11, 19)}] <b>${l.level}</b> (${l.component}): ${l.message}</div>`)
    .join("");
}

async function loadState() {
  try {
    currentState = await apiFetch("/api/state");
    renderChannel(currentState);
    renderProviders(currentState);
    renderCalendar(currentState);
    renderJobs(currentState);
    renderAnalyticsAndLogs(currentState);
  } catch (err) {
    alert("Dashboard error: " + err.message);
  }
}

window.openPreview = async (jobUid) => {
  const tokenParam = tokenInput.value.trim() ? `?token=${encodeURIComponent(tokenInput.value.trim())}` : "";
  document.getElementById("previewSection").style.display = "block";
  document.getElementById("previewTitle").textContent = `Preview: ${jobUid}`;
  document.getElementById("videoPreview").src = `/api/media/${jobUid}/video`;
  document.getElementById("audioPreview").src = `/api/media/${jobUid}/voice`;
  document.getElementById("thumbPreview").src = `/api/media/${jobUid}/thumbnail`;
  try {
    const scriptData = await apiFetch(`/api/media/${jobUid}/script`);
    document.getElementById("scriptPreview").textContent = JSON.stringify(scriptData, null, 2);
  } catch {
    document.getElementById("scriptPreview").textContent = "Script preview not available yet.";
  }
};

window.retryJob = async (id) => { await apiFetch(`/api/jobs/${id}/retry`, { method: "POST" }); loadState(); };
window.uploadJob = async (id) => { await apiFetch(`/api/jobs/${id}/upload`, { method: "POST" }); loadState(); };

document.getElementById("closePreviewBtn").onclick = () => { document.getElementById("previewSection").style.display = "none"; };
document.getElementById("refreshBtn").onclick = loadState;
document.getElementById("toggleAutoBtn").onclick = async () => {
  const next = !Boolean(currentState?.schedule?.automation_enabled);
  await apiFetch("/api/automation/toggle", { method: "POST", body: JSON.stringify({ enabled: next }) });
  loadState();
};
document.getElementById("runNowBtn").onclick = async () => {
  await apiFetch("/api/jobs/run-now", {
    method: "POST",
    body: JSON.stringify({
      category: document.getElementById("manualCategory").value,
      topic_seed: document.getElementById("manualTopic").value.trim() || null,
      allow_upload: document.getElementById("manualAllowUpload").checked,
    }),
  });
  setTimeout(loadState, 800);
};
document.getElementById("saveScheduleBtn").onclick = async () => {
  const existingSlots = currentState?.schedule?.weekly_slots || [];
  const timeIst = document.getElementById("schedTime").value || "19:00";
  const updatedSlots = existingSlots.map((s) => ({ ...s, time_ist: timeIst }));
  await apiFetch("/api/schedule", {
    method: "PUT",
    body: JSON.stringify({
      publish_time_ist: timeIst,
      weekly_target: Number(document.getElementById("schedTarget").value),
      min_duration_sec: Number(document.getElementById("schedMinSec").value),
      max_duration_sec: Number(document.getElementById("schedMaxSec").value),
      weekly_slots: updatedSlots,
    }),
  });
  loadState();
};
document.getElementById("ytAuthBtn").onclick = async () => {
  try { await apiFetch("/api/youtube/authorize", { method: "POST" }); loadState(); }
  catch (err) { alert(err.message); }
};
document.getElementById("ytDisconnectBtn").onclick = async () => {
  await apiFetch("/api/youtube/disconnect", { method: "POST" }); loadState();
};
document.getElementById("syncAnalyticsBtn").onclick = async () => {
  await apiFetch("/api/analytics/sync", { method: "POST" }); loadState();
};

loadState();
setInterval(loadState, 15000);
