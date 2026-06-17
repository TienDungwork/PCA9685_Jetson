import { useState, useCallback, useRef, useEffect } from 'react';
import CircularGauge from './CircularGauge';
import './JointCard.css';

export default function JointCard({
  name,
  config,
  onMove,
  onRelease,
  onRename,
  onSaveLayoutPoint,
  emergencyStopped = false,
}) {
  const { channel, min_angle, max_angle, angle, layout } = config;
  const released = angle == null;
  const [sliderVal, setSliderVal] = useState(angle ?? min_angle);
  const [loading, setLoading] = useState(false);
  const [editing, setEditing] = useState(false);
  const [editName, setEditName] = useState(name);
  const editRef = useRef(null);
  const hasLayoutTargets = layout && Number.isFinite(layout.start_angle) && Number.isFinite(layout.done_angle);
  const startTarget = hasLayoutTargets ? Number(layout.start_angle) : min_angle;
  const doneTarget = hasLayoutTargets ? Number(layout.done_angle) : max_angle;

  // Keep local slider/input value in sync with real angle from backend.
  // Without this, "Move" can send an old stale value and look random.
  useEffect(() => {
    if (Number.isFinite(angle)) {
      setSliderVal(Number(angle));
    }
  }, [angle, name]);

  // Auto-focus and select text when entering edit mode
  useEffect(() => {
    if (editing && editRef.current) {
      editRef.current.focus();
      editRef.current.select();
    }
  }, [editing]);

  const handleDoubleClick = () => {
    setEditName(name);
    setEditing(true);
  };

  const handleRenameKeyDown = async (e) => {
    if (e.key === 'Enter') {
      e.preventDefault();
      const newName = editName.trim();
      if (!newName || newName === name) {
        setEditing(false);
        return;
      }
      try {
        await onRename(name, newName);
      } catch {
        // If rename fails, the parent will show a toast
      }
      setEditing(false);
    } else if (e.key === 'Escape') {
      setEditName(name);
      setEditing(false);
    }
  };

  const handleRenameBlur = () => {
    setEditName(name);
    setEditing(false);
  };

  const handleSliderChange = (e) => {
    setSliderVal(Number(e.target.value));
  };

  const handleNumberChange = (e) => {
    const v = Number(e.target.value);
    if (!isNaN(v)) setSliderVal(v);
  };

  const doMove = useCallback(async (targetAngle) => {
    const clamped = Math.max(min_angle, Math.min(max_angle, targetAngle));
    setSliderVal(clamped);
    setLoading(true);
    try {
      await onMove(name, clamped);
    } finally {
      setLoading(false);
    }
  }, [name, min_angle, max_angle, onMove]);

  const handleMove = useCallback(() => doMove(sliderVal), [doMove, sliderVal]);

  const handleRelease = useCallback(async () => {
    setLoading(true);
    try {
      await onRelease(name);
    } finally {
      setLoading(false);
    }
  }, [name, onRelease]);

  const handleKeyDown = (e) => {
    if (e.key === 'Enter') handleMove();
  };

  // Quick control handlers
  const handleStart = () => onSaveLayoutPoint(name, 'start', captureAngle);
  const handleDone = () => onSaveLayoutPoint(name, 'done', captureAngle);
  const handleMinus10 = () => {
    const current = angle ?? sliderVal;
    doMove(current - 10);
  };
  const handlePlus10 = () => {
    const current = angle ?? sliderVal;
    doMove(current + 10);
  };

  const displayAngle = released ? sliderVal : angle;
  const captureAngle = Number.isFinite(displayAngle) ? Number(displayAngle) : Number(sliderVal);

  return (
    <div className={`joint-card glass-card ${released ? 'joint-released' : ''} ${loading ? 'joint-loading' : ''}`}>
      {/* SVG gradient definition for gauge */}
      <svg width="0" height="0" style={{ position: 'absolute' }}>
        <defs>
          <linearGradient id="gaugeGradient" x1="0%" y1="0%" x2="100%" y2="100%">
            <stop offset="0%" stopColor="#4f6df5" />
            <stop offset="100%" stopColor="#a78bfa" />
          </linearGradient>
        </defs>
      </svg>

      <div className="joint-header">
        <div className="joint-info">
          <h3
            className={`joint-name ${editing ? 'joint-name-hidden' : ''}`}
            onDoubleClick={handleDoubleClick}
            title="Double-click to rename"
          >
            {name}
          </h3>
          {editing && (
            <input
              ref={editRef}
              type="text"
              className="joint-name-input"
              value={editName}
              onChange={(e) => setEditName(e.target.value)}
              onKeyDown={handleRenameKeyDown}
              onBlur={handleRenameBlur}
              id={`rename-input-${name}`}
            />
          )}
        </div>
        <div className={`joint-status ${released ? 'status-released' : 'status-active'}`}>
          {released ? 'Released' : 'Active'}
        </div>
      </div>

      <div className="joint-gauge-area">
        <CircularGauge
          angle={displayAngle}
          minAngle={min_angle}
          maxAngle={max_angle}
          size={88}
          released={released}
        />
      </div>

      {/* Quick Controls: Start / -10 / +10 / Done */}
      <div className="quick-controls">
        <button
          className="qc-btn qc-start"
          onClick={handleStart}
          disabled={loading || emergencyStopped}
          title={`Save start at ${Math.round(captureAngle)}°`}
          id={`start-${name}`}
        >
          <svg width="12" height="12" viewBox="0 0 24 24" fill="currentColor">
            <path d="M6 6h2v12H6zm3.5 6l8.5 6V6z" />
          </svg>
          Start
        </button>
        <button
          className="qc-btn qc-minus"
          onClick={handleMinus10}
          disabled={loading || emergencyStopped}
          title="−10°"
          id={`minus10-${name}`}
        >
          −10
        </button>
        <span className="qc-angle">{Math.round(displayAngle)}°</span>
        <button
          className="qc-btn qc-plus"
          onClick={handlePlus10}
          disabled={loading || emergencyStopped}
          title="+10°"
          id={`plus10-${name}`}
        >
          +10
        </button>
        <button
          className="qc-btn qc-done"
          onClick={handleDone}
          disabled={loading || emergencyStopped}
          title={`Save done at ${Math.round(captureAngle)}°`}
          id={`done-${name}`}
        >
          Done
          <svg width="12" height="12" viewBox="0 0 24 24" fill="currentColor">
            <path d="M16 18h2V6h-2zM6 6v12l8.5-6z" />
          </svg>
        </button>
      </div>

      {/* Slider */}
      <div className="joint-controls">
        <div className="slider-row">
          <input
            type="range"
            min={min_angle}
            max={max_angle}
            step="1"
            value={sliderVal}
            onChange={handleSliderChange}
            disabled={loading || emergencyStopped}
            id={`slider-${name}`}
            className="joint-slider"
          />
        </div>
        <div className="control-row">
          <input
            type="number"
            min={min_angle}
            max={max_angle}
            step="1"
            value={sliderVal}
            onChange={handleNumberChange}
            onKeyDown={handleKeyDown}
            disabled={loading || emergencyStopped}
            className="angle-input"
            id={`input-${name}`}
          />
          <button
            className="btn btn-primary btn-sm"
            onClick={handleMove}
            disabled={loading || emergencyStopped}
            id={`move-${name}`}
          >
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
              <polygon points="5 3 19 12 5 21 5 3" />
            </svg>
            Move
          </button>
          <button
            className="btn btn-secondary btn-sm"
            onClick={handleRelease}
            disabled={loading || emergencyStopped}
            id={`release-${name}`}
          >
            Release
          </button>
        </div>
      </div>
    </div>
  );
}
