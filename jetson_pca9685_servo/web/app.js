const logsEl = document.getElementById("logs");
const jointsContainer = document.getElementById("jointsContainer");
const backendEl = document.getElementById("backend");
const poseSelect = document.getElementById("poseSelect");
const poseNameInput = document.getElementById("poseNameInput");
const sweepJointSelect = document.getElementById("sweepJointSelect");

let latestState = null;
let latestProfiles = null;

function log(msg, data = null) {
  const t = new Date().toLocaleTimeString();
  const line = `[${t}] ${msg}`;
  logsEl.textContent = data ? `${line}\n${JSON.stringify(data, null, 2)}\n\n${logsEl.textContent}` : `${line}\n${logsEl.textContent}`;
}

async function api(path, options = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  const data = await res.json();
  if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
  return data;
}

function buildJointRow(name, cfg) {
  const row = document.createElement("div");
  row.className = "joint-card";
  const angle = cfg.angle == null ? 0 : cfg.angle;

  row.innerHTML = `
    <div><strong>${name}</strong> (ch ${cfg.channel}, range ${cfg.min_angle}-${cfg.max_angle})</div>
    <div class="row">
      <input id="slider-${name}" type="range" min="${cfg.min_angle}" max="${cfg.max_angle}" step="1" value="${angle}">
      <input id="number-${name}" type="number" min="${cfg.min_angle}" max="${cfg.max_angle}" step="1" value="${angle}">
      <button id="move-${name}" class="primary">Move</button>
      <button id="release-${name}">Release</button>
    </div>
  `;

  const slider = row.querySelector(`#slider-${CSS.escape(name)}`);
  const number = row.querySelector(`#number-${CSS.escape(name)}`);
  const moveBtn = row.querySelector(`#move-${CSS.escape(name)}`);
  const releaseBtn = row.querySelector(`#release-${CSS.escape(name)}`);

  slider.addEventListener("input", () => {
    number.value = slider.value;
  });
  number.addEventListener("input", () => {
    slider.value = number.value;
  });

  moveBtn.addEventListener("click", async () => {
    try {
      const val = Number(number.value);
      const result = await api(`/joints/${encodeURIComponent(name)}/move`, {
        method: "POST",
        body: JSON.stringify({ angle: val }),
      });
      log(`Moved ${name} to ${result.applied_angle}`);
      await refreshAll();
    } catch (err) {
      log(`Move failed for ${name}: ${err.message}`);
    }
  });

  releaseBtn.addEventListener("click", async () => {
    try {
      await api(`/joints/${encodeURIComponent(name)}/release`, { method: "POST" });
      log(`Released ${name}`);
      await refreshAll();
    } catch (err) {
      log(`Release failed for ${name}: ${err.message}`);
    }
  });

  return row;
}

function renderJoints() {
  jointsContainer.innerHTML = "";
  if (!latestState) return;
  Object.entries(latestState.joints).forEach(([name, cfg]) => {
    jointsContainer.appendChild(buildJointRow(name, cfg));
  });
}

function renderPoseSelect() {
  poseSelect.innerHTML = "";
  const poses = latestProfiles?.poses || {};
  const names = Object.keys(poses);
  if (names.length === 0) {
    const opt = document.createElement("option");
    opt.value = "";
    opt.textContent = "(no pose)";
    poseSelect.appendChild(opt);
    return;
  }
  names.forEach((name) => {
    const opt = document.createElement("option");
    opt.value = name;
    opt.textContent = name;
    poseSelect.appendChild(opt);
  });
}

function renderSweepJointOptions() {
  sweepJointSelect.innerHTML = "";
  if (!latestState) return;
  Object.keys(latestState.joints).forEach((name) => {
    const opt = document.createElement("option");
    opt.value = name;
    opt.textContent = name;
    sweepJointSelect.appendChild(opt);
  });
}

async function refreshAll() {
  latestState = await api("/joints");
  latestProfiles = await api("/profiles");
  backendEl.textContent = latestState.backend;
  renderJoints();
  renderPoseSelect();
  renderSweepJointOptions();
}

document.getElementById("refreshBtn").addEventListener("click", async () => {
  try {
    await refreshAll();
    log("State refreshed");
  } catch (err) {
    log(`Refresh failed: ${err.message}`);
  }
});

document.getElementById("releaseAllBtn").addEventListener("click", async () => {
  try {
    await api("/joints/release-all", { method: "POST" });
    log("Released all joints");
    await refreshAll();
  } catch (err) {
    log(`Release all failed: ${err.message}`);
  }
});

document.getElementById("saveCurrentPoseBtn").addEventListener("click", async () => {
  try {
    const name = poseNameInput.value.trim();
    if (!name) {
      log("Pose name is required");
      return;
    }
    const angles = {};
    Object.entries(latestState.joints).forEach(([jointName, cfg]) => {
      if (cfg.angle != null) angles[jointName] = cfg.angle;
    });
    await api("/poses", {
      method: "POST",
      body: JSON.stringify({
        name,
        angles,
        metadata: { source: "web-ui" },
      }),
    });
    log(`Saved pose: ${name}`, angles);
    await refreshAll();
  } catch (err) {
    log(`Save pose failed: ${err.message}`);
  }
});

document.getElementById("applyPoseBtn").addEventListener("click", async () => {
  try {
    const name = poseSelect.value;
    if (!name) return;
    const result = await api(`/poses/${encodeURIComponent(name)}/apply`, { method: "POST" });
    log(`Applied pose: ${name}`, result.applied);
    await refreshAll();
  } catch (err) {
    log(`Apply pose failed: ${err.message}`);
  }
});

document.getElementById("deletePoseBtn").addEventListener("click", async () => {
  try {
    const name = poseSelect.value;
    if (!name) return;
    await api(`/poses/${encodeURIComponent(name)}`, { method: "DELETE" });
    log(`Deleted pose: ${name}`);
    await refreshAll();
  } catch (err) {
    log(`Delete pose failed: ${err.message}`);
  }
});

document.getElementById("sweepBtn").addEventListener("click", async () => {
  try {
    const joint = sweepJointSelect.value;
    const start = Number(document.getElementById("sweepStart").value);
    const end = Number(document.getElementById("sweepEnd").value);
    const step = Number(document.getElementById("sweepStep").value);
    const hold = Number(document.getElementById("sweepHold").value);
    const result = await api(`/joints/${encodeURIComponent(joint)}/sweep`, {
      method: "POST",
      body: JSON.stringify({
        start_angle: start,
        end_angle: end,
        step,
        hold_ms: hold,
        save_as_calibration: true,
        notes: "saved from web-ui",
      }),
    });
    log(`Sweep done for ${joint}`, result);
    await refreshAll();
  } catch (err) {
    log(`Sweep failed: ${err.message}`);
  }
});

refreshAll().then(() => log("Web UI ready")).catch((err) => log(`Init failed: ${err.message}`));
