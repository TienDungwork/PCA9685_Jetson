import * as api from '../api';
import './PosesPanel.css';

export default function PosesPanel({ poses, onRefresh, toast, emergencyStopped = false }) {
  const poseEntries = poses ? Object.entries(poses) : [];

  const handleApply = async (name) => {
    if (emergencyStopped) {
      toast.warning('Emergency stop is active. Reset E-Stop to apply poses.');
      return;
    }
    try {
      const result = await api.applyPose(name);
      toast.success(`Applied pose: ${name}`);
      await onRefresh();
    } catch (err) {
      toast.error(`Apply pose failed: ${err.message}`);
    }
  };

  const handleDelete = async (name) => {
    if (!confirm(`Delete pose "${name}"? This cannot be undone.`)) return;
    try {
      await api.deletePose(name);
      toast.success(`Deleted pose: ${name}`);
      await onRefresh();
    } catch (err) {
      toast.error(`Delete pose failed: ${err.message}`);
    }
  };

  return (
    <div className="poses-panel animate-in" id="poses-panel">
      {poseEntries.length === 0 ? (
        <div className="empty-state glass-card">
          <svg width="48" height="48" viewBox="0 0 24 24" fill="none" stroke="var(--text-muted)" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round">
            <path d="M19 21l-7-5-7 5V5a2 2 0 012-2h10a2 2 0 012 2z" />
          </svg>
          <p>No poses saved yet.</p>
          <p className="empty-hint">Go to Dashboard, set joint angles, and click "Save Pose".</p>
        </div>
      ) : (
        <div className="poses-grid">
          {poseEntries.map(([name, data], i) => (
            <div
              className="pose-card glass-card"
              key={name}
              style={{ animationDelay: `${i * 60}ms` }}
            >
              <div className="pose-card-header">
                <h3 className="pose-name">{name}</h3>
                {data.metadata?.source && (
                  <span className="pose-source">{data.metadata.source}</span>
                )}
              </div>

              <div className="pose-angles">
                {Object.entries(data.angles || {}).map(([joint, angle]) => (
                  <div key={joint} className="pose-angle-item">
                    <span className="pose-joint-name">{joint}</span>
                    <span className="pose-angle-value">{Math.round(angle)}°</span>
                  </div>
                ))}
              </div>

              {data.saved_at && (
                <div className="pose-timestamp">
                  {new Date(data.saved_at).toLocaleString()}
                </div>
              )}

              <div className="pose-actions">
                <button
                  className="btn btn-primary btn-sm"
                  onClick={() => handleApply(name)}
                  disabled={emergencyStopped}
                  id={`apply-pose-${name}`}
                >
                  <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
                    <polygon points="5 3 19 12 5 21 5 3" />
                  </svg>
                  Apply
                </button>
                <button
                  className="btn btn-danger btn-sm"
                  onClick={() => handleDelete(name)}
                  id={`delete-pose-${name}`}
                >
                  <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
                    <polyline points="3 6 5 6 21 6" /><path d="M19 6v14a2 2 0 01-2 2H7a2 2 0 01-2-2V6m3 0V4a2 2 0 012-2h4a2 2 0 012 2v2" />
                  </svg>
                  Delete
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
