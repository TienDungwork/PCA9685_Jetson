import { useState, useRef, useEffect } from 'react';
import * as api from '../api';
import './LogsPanel.css';

export default function LogsPanel({ logs }) {
  const logsEndRef = useRef(null);
  const [autoScroll, setAutoScroll] = useState(true);
  const [filter, setFilter] = useState('');
  const [traceRunning, setTraceRunning] = useState(false);
  const [traceFile, setTraceFile] = useState('');
  const [traceLines, setTraceLines] = useState([]);
  const [loadingTrace, setLoadingTrace] = useState(false);

  useEffect(() => {
    if (autoScroll && logsEndRef.current) {
      logsEndRef.current.scrollIntoView({ behavior: 'smooth' });
    }
  }, [logs, autoScroll, traceLines]);

  useEffect(() => {
    let mounted = true;
    let timer = null;

    const refreshTrace = async () => {
      try {
        const data = await api.getPwmTraceStatus();
        if (!mounted) return;
        setTraceRunning(Boolean(data.running));
        setTraceFile(data.log_file || '');
        setTraceLines(Array.isArray(data.lines) ? data.lines : []);
      } catch {
        if (!mounted) return;
      }
    };

    refreshTrace();
    timer = setInterval(refreshTrace, 500);
    return () => {
      mounted = false;
      if (timer) clearInterval(timer);
    };
  }, []);

  const filteredLogs = filter
    ? logs.filter(l => l.message.toLowerCase().includes(filter.toLowerCase()))
    : logs;

  const handleStartTrace = async () => {
    setLoadingTrace(true);
    try {
      const data = await api.startPwmTrace(100, true);
      setTraceRunning(Boolean(data.running));
      setTraceFile(data.log_file || '');
    } finally {
      setLoadingTrace(false);
    }
  };

  const handleStopTrace = async () => {
    setLoadingTrace(true);
    try {
      const data = await api.stopPwmTrace();
      setTraceRunning(Boolean(data.running));
      setTraceFile(data.log_file || '');
    } finally {
      setLoadingTrace(false);
    }
  };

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
          className={`btn btn-sm ${traceRunning ? 'btn-warning' : 'btn-success'}`}
          onClick={traceRunning ? handleStopTrace : handleStartTrace}
          disabled={loadingTrace}
          title={traceRunning ? 'Stop PWM trace monitor' : 'Start PWM trace monitor'}
          id="pwm-trace-toggle"
        >
          {traceRunning ? 'Stop PWM Trace' : 'Start PWM Trace'}
        </button>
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
        {traceRunning && traceFile && (
          <div className="trace-meta">
            <span className="trace-pill trace-on">Recording</span>
            <span className="trace-file">{traceFile}</span>
          </div>
        )}

        {traceLines.length > 0 && (
          <div className="trace-lines">
            {traceLines.map((line, i) => (
              <div key={`trace-${i}`} className={`log-entry ${line.includes('SUSPECT') ? 'log-error' : 'log-info'}`}>
                <span className="log-type-badge log-type-info">pwm</span>
                <span className="log-message">{line}</span>
              </div>
            ))}
          </div>
        )}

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
