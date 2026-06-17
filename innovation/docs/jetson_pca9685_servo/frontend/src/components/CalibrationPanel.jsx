import { useEffect, useState } from 'react';
import * as api from '../api';
import './CalibrationPanel.css';

export default function CalibrationPanel({ joints, onRefresh, toast, emergencyStopped = false, settings = {} }) {
  const [togglingJoint, setTogglingJoint] = useState('');
  const [savingSettings, setSavingSettings] = useState(false);
  const [defaultSpeedInput, setDefaultSpeedInput] = useState(
    Number(settings.default_move_speed_dps ?? 10)
  );
  const [startupSpeedInput, setStartupSpeedInput] = useState(
    Number(settings.startup_speed_dps ?? 10)
  );
  const jointEntries = joints ? Object.entries(joints) : [];

  useEffect(() => {
    if (savingSettings) return;
    const targetDefault = Number(settings.default_move_speed_dps ?? 10);
    const targetStartup = Number(settings.startup_speed_dps ?? 10);
    if (!Number.isNaN(targetDefault)) setDefaultSpeedInput(targetDefault);
    if (!Number.isNaN(targetStartup)) setStartupSpeedInput(targetStartup);
  }, [settings, savingSettings]);

  const handleToggleLayout = async (jointName, enabled) => {
    setTogglingJoint(jointName);
    try {
      await api.setLayoutEnabled(jointName, enabled);
      toast.success(`${jointName} threshold ${enabled ? 'enabled' : 'disabled'}`);
      await onRefresh();
    } catch (err) {
      toast.error(`Toggle layout failed: ${err.message}`);
    } finally {
      setTogglingJoint('');
    }
  };

  const handleSaveSpeedSettings = async () => {
    if (defaultSpeedInput <= 0 || startupSpeedInput <= 0) {
      toast.warning('Speed must be > 0');
      return;
    }
    setSavingSettings(true);
    try {
      await api.updateSettings({
        default_move_speed_dps: Number(defaultSpeedInput),
        startup_speed_dps: Number(startupSpeedInput),
      });
      toast.success('Speed settings saved');
      await onRefresh();
    } catch (err) {
      toast.error(`Save settings failed: ${err.message}`);
    } finally {
      setSavingSettings(false);
    }
  };

  return (
    <div className="calibration-panel animate-in" id="calibration-panel">
      <div className="calibration-form glass-card settings-card">
        <div className="settings-title">Speed Settings</div>
        <div className="settings-grid">
          <label className="settings-field">
            <span>Default move speed (deg/s)</span>
            <input
              type="number"
              min="1"
              step="1"
              value={defaultSpeedInput}
              onChange={(e) => setDefaultSpeedInput(Number(e.target.value))}
            />
          </label>
          <label className="settings-field">
            <span>Startup speed (deg/s)</span>
            <input
              type="number"
              min="1"
              step="1"
              value={startupSpeedInput}
              onChange={(e) => setStartupSpeedInput(Number(e.target.value))}
            />
          </label>
          <button
            className="btn btn-primary"
            onClick={handleSaveSpeedSettings}
            disabled={savingSettings}
            id="save-speed-settings-btn"
          >
            Save Speed
          </button>
        </div>
        <div className="layout-hint">
          10 deg/s ~= 1 deg per 100 ms.
        </div>
      </div>

      <div className="calibration-form glass-card">
        {jointEntries.length === 0 ? (
          <div className="layout-hint">No joints found.</div>
        ) : (
          <div className="layout-list">
            {jointEntries.map(([jointName, cfg]) => {
              const layout = cfg.layout || null;
              const isBusy = togglingJoint === jointName;
              const isOn = layout?.enabled;
              return (
                <div className={`layout-row ${isOn ? 'layout-row-on' : ''}`} key={jointName}>
                  <span className="layout-joint-name">{jointName}</span>
                  <div className="layout-angles">
                    {layout ? (
                      <>
                        <span className="layout-angle-label">Start <strong>{Math.round(layout.start_angle)}°</strong></span>
                        <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" className="layout-arrow">
                          <line x1="5" y1="12" x2="19" y2="12" /><polyline points="12 5 19 12 12 19" />
                        </svg>
                        <span className="layout-angle-label">Done <strong>{Math.round(layout.done_angle)}°</strong></span>
                      </>
                    ) : (
                      <span className="layout-no-data">Not saved</span>
                    )}
                  </div>
                  <button
                    className={`layout-toggle ${isOn ? 'layout-toggle-on' : 'layout-toggle-off'}`}
                    onClick={() => handleToggleLayout(jointName, !isOn)}
                    disabled={isBusy || !layout || emergencyStopped}
                    id={`toggle-layout-${jointName}`}
                    title={isOn ? 'Disable threshold' : 'Enable threshold'}
                  >
                    <span className="toggle-track">
                      <span className="toggle-thumb" />
                    </span>
                    <span className="toggle-label">{isOn ? 'ON' : 'OFF'}</span>
                  </button>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}
