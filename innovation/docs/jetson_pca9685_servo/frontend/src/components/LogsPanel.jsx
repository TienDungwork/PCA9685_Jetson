import { useState, useRef, useEffect } from 'react';
import './LogsPanel.css';

export default function LogsPanel({ logs }) {
  const logsEndRef = useRef(null);
  const [autoScroll, setAutoScroll] = useState(true);
  const [filter, setFilter] = useState('');

  useEffect(() => {
    if (autoScroll && logsEndRef.current) {
      logsEndRef.current.scrollIntoView({ behavior: 'smooth' });
    }
  }, [logs, autoScroll]);

  const filteredLogs = filter
    ? logs.filter(l => l.message.toLowerCase().includes(filter.toLowerCase()))
    : logs;

  return (
    <div className="logs-panel animate-in" id="logs-panel">
      <div className="logs-toolbar">
        <input
          type="text"
          placeholder="Filter logs..."
          value={filter}
          onChange={e => setFilter(e.target.value)}
          className="logs-filter"
          id="logs-filter"
        />
        <span className="panel-desc" style={{ fontSize: '0.75rem', whiteSpace: 'nowrap' }}>{logs.length} entries</span>
        <button
          className={`btn btn-sm ${autoScroll ? 'btn-primary' : 'btn-secondary'}`}
          onClick={() => setAutoScroll(!autoScroll)}
          title="Auto-scroll"
          id="auto-scroll-toggle"
        >
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
            <line x1="12" y1="5" x2="12" y2="19" /><polyline points="19 12 12 19 5 12" />
          </svg>
        </button>
      </div>

      <div className="logs-container glass-card">
        {filteredLogs.length === 0 ? (
          <div className="logs-empty">
            {filter ? 'No matching logs.' : 'No logs yet.'}
          </div>
        ) : (
          <div className="logs-list">
            {filteredLogs.map((log, i) => (
              <div
                key={log.id || i}
                className={`log-entry log-${log.type}`}
              >
                <span className="log-time">{log.time}</span>
                <span className={`log-type-badge log-type-${log.type}`}>{log.type}</span>
                <span className="log-message">{log.message}</span>
              </div>
            ))}
            <div ref={logsEndRef} />
          </div>
        )}
      </div>
    </div>
  );
}
