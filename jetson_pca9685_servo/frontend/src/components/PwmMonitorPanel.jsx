import { useEffect, useMemo, useState } from 'react';
import * as api from '../api';
import './PwmMonitorPanel.css';

function PwmCard({ name, item }) {
  const appearsOff = Boolean(item.full_off) || (!item.full_on && Number(item.on_tick) === 0 && Number(item.off_tick) === 0);
  return (
    <div className={`pwm-card glass-card ${appearsOff ? 'pwm-off' : 'pwm-on'}`}>
      <div className="pwm-card-head">
        <strong>{name}</strong>
        <span className="pwm-channel">CH {item.channel}</span>
      </div>
      <div className="pwm-line"><span>on_tick</span><b>{item.on_tick}</b></div>
      <div className="pwm-line"><span>off_tick</span><b>{item.off_tick}</b></div>
      <div className="pwm-line"><span>full_on</span><b>{String(item.full_on)}</b></div>
      <div className="pwm-line"><span>full_off</span><b>{String(item.full_off)}</b></div>
      <div className="pwm-line"><span>api_angle</span><b>{item.angle == null ? 'null' : Number(item.angle).toFixed(1)}</b></div>
      <div className={`pwm-state ${appearsOff ? 'state-off' : 'state-on'}`}>
        {appearsOff ? 'PWM OFF' : 'PWM ACTIVE'}
      </div>
    </div>
  );
}

export default function PwmMonitorPanel({ toast }) {
  const [data, setData] = useState(null);
  const [err, setErr] = useState('');
  const [loading, setLoading] = useState(false);
  const [traceBusy, setTraceBusy] = useState(false);

  const refresh = async () => {
    setLoading(true);
    try {
      const live = await api.getPwmLive();
      setData(live);
      setErr('');
    } catch (e) {
      setErr(e.message || 'Failed to fetch PWM data');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    let mounted = true;
    const tick = async () => {
      try {
        const live = await api.getPwmLive();
        if (!mounted) return;
        setData(live);
        setErr('');
      } catch (e) {
        if (!mounted) return;
        setErr(e.message || 'Failed to fetch PWM data');
      }
    };
    tick();
    const timer = setInterval(tick, 400);
    return () => {
      mounted = false;
      clearInterval(timer);
    };
  }, []);

  const channels = useMemo(() => {
    const ch = data?.channels || {};
    return Object.entries(ch).sort((a, b) => Number(a[1].channel) - Number(b[1].channel));
  }, [data]);

  const handleToggleTrace = async () => {
    if (!data) return;
    setTraceBusy(true);
    try {
      if (data.trace_running) {
        await api.stopPwmTrace();
        toast?.info?.('Stopped PWM trace file recording');
      } else {
        const result = await api.startPwmTrace(100, true);
        toast?.success?.(`Started PWM trace recording: ${result.log_file || ''}`);
      }
      await refresh();
    } catch (e) {
      toast?.error?.(e.message || 'Toggle trace failed');
    } finally {
      setTraceBusy(false);
    }
  };

  return (
    <div className="pwm-monitor animate-in" id="pwm-monitor-panel">
      <div className="pwm-toolbar glass-card">
        <div className="pwm-meta">
          {data?.emergency_stopped && (
            <span className="pwm-pill pill-danger">E-STOP</span>
          )}
          {data?.trace_running && (
            <span className="pwm-pill pill-ok">Recording</span>
          )}
          <span className="pwm-time">{data?.timestamp || ''}</span>
        </div>
        <div className="pwm-actions">
          <button className="btn btn-secondary btn-sm" onClick={refresh} disabled={loading}>Refresh</button>
          <button
            className={`btn btn-sm ${data?.trace_running ? 'btn-warning' : 'btn-success'}`}
            onClick={handleToggleTrace}
            disabled={traceBusy}
          >
            {data?.trace_running ? 'Stop Recording' : 'Start Recording'}
          </button>
        </div>
      </div>

      {data?.trace_log_file && (
        <div className="pwm-log-file glass-card">{data.trace_log_file}</div>
      )}

      {err && <div className="pwm-error glass-card">{err}</div>}

      <div className="pwm-grid">
        {channels.map(([name, item]) => (
          <PwmCard key={name} name={name} item={item} />
        ))}
      </div>
    </div>
  );
}
