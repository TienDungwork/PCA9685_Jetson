// API utility for communicating with FastAPI backend

const BASE = '';  // Uses Vite proxy in dev, relative path in production

export async function api(path, options = {}) {
  const res = await fetch(`${BASE}${path}`, {
    headers: { 'Content-Type': 'application/json' },
    ...options,
  });
  const text = await res.text();
  let data = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = { raw: text };
    }
  }
  if (!res.ok) {
    const detail = data && typeof data === 'object' ? data.detail : null;
    throw new Error(detail || (typeof text === 'string' && text.trim()) || `HTTP ${res.status}`);
  }
  return data;
}

export async function getJoints() {
  return api('/joints');
}

export async function moveJoint(jointName, angle) {
  return api(`/joints/${encodeURIComponent(jointName)}/move`, {
    method: 'POST',
    body: JSON.stringify({ angle }),
  });
}

export async function moveMany(targets, stepDelayMs = 0) {
  return api('/joints/move', {
    method: 'POST',
    body: JSON.stringify({ targets, step_delay_ms: stepDelayMs }),
  });
}

export async function releaseJoint(jointName) {
  return api(`/joints/${encodeURIComponent(jointName)}/release`, { method: 'POST' });
}

export async function releaseAll() {
  return api('/joints/release-all', { method: 'POST' });
}

export async function renameJoint(jointName, newName) {
  return api(`/joints/${encodeURIComponent(jointName)}/rename`, {
    method: 'PUT',
    body: JSON.stringify({ new_name: newName }),
  });
}

export async function getProfiles() {
  return api('/profiles');
}

export async function savePose(name, angles, metadata = {}) {
  return api('/poses', {
    method: 'POST',
    body: JSON.stringify({ name, angles, metadata }),
  });
}

export async function applyPose(name) {
  return api(`/poses/${encodeURIComponent(name)}/apply`, { method: 'POST' });
}

export async function deletePose(name) {
  return api(`/poses/${encodeURIComponent(name)}`, { method: 'DELETE' });
}

export async function sweepJoint(jointName, { startAngle, endAngle, step, holdMs, saveAsCalibration = true, notes = '' }) {
  return api(`/joints/${encodeURIComponent(jointName)}/sweep`, {
    method: 'POST',
    body: JSON.stringify({
      start_angle: startAngle,
      end_angle: endAngle,
      step,
      hold_ms: holdMs,
      save_as_calibration: saveAsCalibration,
      notes,
    }),
  });
}

export async function checkHealth() {
  return api('/health');
}

export async function emergencyStop() {
  return api('/emergency/stop', { method: 'POST' });
}

export async function emergencyReset() {
  return api('/emergency/reset', { method: 'POST' });
}

export async function saveLayout(jointName, startAngle, doneAngle, enabled = true) {
  return api(`/layouts/${encodeURIComponent(jointName)}`, {
    method: 'POST',
    body: JSON.stringify({
      start_angle: startAngle,
      done_angle: doneAngle,
      enabled,
    }),
  });
}

export async function setLayoutEnabled(jointName, enabled) {
  return api(`/layouts/${encodeURIComponent(jointName)}/enabled`, {
    method: 'POST',
    body: JSON.stringify({ enabled }),
  });
}

export async function getSettings() {
  return api('/settings');
}

export async function updateSettings(payload) {
  return api('/settings', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export async function getPwmTraceStatus() {
  return api('/trace/pwm');
}

export async function startPwmTrace(intervalMs = 100, writeFile = true) {
  return api('/trace/pwm/start', {
    method: 'POST',
    body: JSON.stringify({
      interval_ms: intervalMs,
      write_file: writeFile,
    }),
  });
}

export async function stopPwmTrace() {
  return api('/trace/pwm/stop', {
    method: 'POST',
  });
}

export async function getPwmLive() {
  return api('/pwm/live');
}
