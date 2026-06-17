import { useState } from 'react';
import JointCard from './JointCard';
import * as api from '../api';
import './Dashboard.css';

export default function Dashboard({ joints, onRefresh, toast, emergencyStopped = false }) {
  const [poseNameInput, setPoseNameInput] = useState('');
  const [saving, setSaving] = useState(false);
  const [, setSavingLayoutPoint] = useState(false);

  const handleMove = async (name, angle) => {
    if (emergencyStopped) {
      toast.warning('Emergency stop is active. Reset E-Stop to continue.');
      return;
    }
    try {
      const result = await api.moveJoint(name, angle);
      toast.success(`Moved ${name} → ${result.applied_angle}°`);
      await onRefresh();
    } catch (err) {
      toast.error(`Move ${name} failed: ${err.message}`);
    }
  };

  const handleRelease = async (name) => {
    try {
      await api.releaseJoint(name);
      toast.success(`Released ${name}`);
      await onRefresh();
    } catch (err) {
      toast.error(`Release ${name} failed: ${err.message}`);
    }
  };

  const handleRename = async (oldName, newName) => {
    try {
      await api.renameJoint(oldName, newName);
      toast.success(`Renamed ${oldName} → ${newName}`);
      await onRefresh();
    } catch (err) {
      toast.error(`Rename failed: ${err.message}`);
      throw err; // re-throw so JointCard knows it failed
    }
  };

  const handleSaveLayoutPoint = async (jointName, pointType, angleValue) => {
    const cfg = joints?.[jointName];
    if (!cfg) {
      toast.error(`Joint not found: ${jointName}`);
      return;
    }
    const currentLayout = cfg.layout || {};
    const fallbackStart = Number.isFinite(cfg.min_angle) ? cfg.min_angle : 0;
    const fallbackDone = Number.isFinite(cfg.max_angle) ? cfg.max_angle : 180;

    const startAngle = pointType === 'start'
      ? angleValue
      : (Number.isFinite(currentLayout.start_angle) ? currentLayout.start_angle : fallbackStart);
    const doneAngle = pointType === 'done'
      ? angleValue
      : (Number.isFinite(currentLayout.done_angle) ? currentLayout.done_angle : fallbackDone);
    const enabled = typeof currentLayout.enabled === 'boolean' ? currentLayout.enabled : false;

    setSavingLayoutPoint(true);
    try {
      await api.saveLayout(jointName, startAngle, doneAngle, enabled);
      toast.success(
        `Saved ${jointName} layout: start ${Math.round(startAngle)}° · done ${Math.round(doneAngle)}°`
      );
      await onRefresh();
    } catch (err) {
      toast.error(`Save layout point failed: ${err.message}`);
    } finally {
      setSavingLayoutPoint(false);
    }
  };

  const handleReleaseAll = async () => {
    if (!confirm('Release all joints? Servos will stop holding position.')) return;
    try {
      await api.releaseAll();
      toast.success('All joints released');
      await onRefresh();
    } catch (err) {
      toast.error(`Release all failed: ${err.message}`);
    }
  };

  const handleSavePose = async () => {
    const name = poseNameInput.trim();
    if (!name) {
      toast.warning('Please enter a pose name');
      return;
    }
    setSaving(true);
    try {
      const angles = {};
      Object.entries(joints).forEach(([jointName, cfg]) => {
        if (cfg.angle != null) angles[jointName] = cfg.angle;
      });
      await api.savePose(name, angles, { source: 'web-ui' });
      toast.success(`Saved pose: ${name}`);
      setPoseNameInput('');
      await onRefresh();
    } catch (err) {
      toast.error(`Save pose failed: ${err.message}`);
    } finally {
      setSaving(false);
    }
  };

  const jointEntries = joints ? Object.entries(joints) : [];

  return (
    <div className="dashboard animate-in" id="dashboard-panel">
      {/* Quick Actions Bar */}
      <div className="quick-actions glass-card">
        <div className="quick-actions-left">
          <button className="btn btn-danger btn-sm" onClick={handleReleaseAll} id="release-all-btn" disabled={emergencyStopped}>
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
              <circle cx="12" cy="12" r="10" /><line x1="8" y1="12" x2="16" y2="12" />
            </svg>
            Release All
          </button>
        </div>
        <div className="quick-actions-right">
          <input
            type="text"
            placeholder="Pose name..."
            value={poseNameInput}
            onChange={e => setPoseNameInput(e.target.value)}
            onKeyDown={e => e.key === 'Enter' && handleSavePose()}
            className="pose-name-input"
            id="pose-name-input"
          />
          <button
            className="btn btn-success btn-sm"
            onClick={handleSavePose}
            disabled={saving || emergencyStopped}
            id="save-pose-btn"
          >
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
              <path d="M19 21H5a2 2 0 01-2-2V5a2 2 0 012-2h11l5 5v11a2 2 0 01-2 2z" />
              <polyline points="17 21 17 13 7 13 7 21" /><polyline points="7 3 7 8 15 8" />
            </svg>
            Save Pose
          </button>
        </div>
      </div>

      {/* Joints Grid */}
      {jointEntries.length === 0 ? (
        <div className="empty-state glass-card">
          <svg width="48" height="48" viewBox="0 0 24 24" fill="none" stroke="var(--text-muted)" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round">
            <circle cx="12" cy="12" r="3" />
            <path d="M19.4 15a1.65 1.65 0 00.33 1.82l.06.06a2 2 0 010 2.83 2 2 0 01-2.83 0l-.06-.06a1.65 1.65 0 00-1.82-.33 1.65 1.65 0 00-1 1.51V21a2 2 0 01-4 0v-.09A1.65 1.65 0 009 19.4a1.65 1.65 0 00-1.82.33l-.06.06a2 2 0 01-2.83-2.83l.06-.06A1.65 1.65 0 004.68 15a1.65 1.65 0 00-1.51-1H3a2 2 0 010-4h.09A1.65 1.65 0 004.6 9a1.65 1.65 0 00-.33-1.82l-.06-.06a2 2 0 012.83-2.83l.06.06A1.65 1.65 0 009 4.68a1.65 1.65 0 001-1.51V3a2 2 0 014 0v.09a1.65 1.65 0 001 1.51 1.65 1.65 0 001.82-.33l.06-.06a2 2 0 012.83 2.83l-.06.06A1.65 1.65 0 0019.4 9a1.65 1.65 0 001.51 1H21a2 2 0 010 4h-.09a1.65 1.65 0 00-1.51 1z" />
          </svg>
          <p>No joints configured. Check the backend connection.</p>
        </div>
      ) : (
        <div className="joints-grid">
          {jointEntries.map(([name, cfg], i) => (
            <JointCard
              key={name}
              name={name}
              config={cfg}
              onMove={handleMove}
              onRelease={handleRelease}
              onRename={handleRename}
              onSaveLayoutPoint={handleSaveLayoutPoint}
              emergencyStopped={emergencyStopped}
              style={{ animationDelay: `${i * 60}ms` }}
            />
          ))}
        </div>
      )}
    </div>
  );
}
