import { useState, useEffect, useCallback, useRef } from 'react';
import Header from './components/Header';
import Dashboard from './components/Dashboard';
import PosesPanel from './components/PosesPanel';
import CalibrationPanel from './components/CalibrationPanel';
import LogsPanel from './components/LogsPanel';
import PwmMonitorPanel from './components/PwmMonitorPanel';
import SimulationPanel from './components/SimulationPanel';
import ToastContainer, { useToast } from './components/Toast';
import * as api from './api';
import './App.css';

let logIdCounter = 0;

export default function App() {
  const [activeTab, setActiveTab] = useState('dashboard');
  const [connected, setConnected] = useState(false);
  const [backend, setBackend] = useState('');
  const [emergencyStopped, setEmergencyStopped] = useState(false);
  const [stoppingEmergency, setStoppingEmergency] = useState(false);
  const [joints, setJoints] = useState({});
  const [poses, setPoses] = useState({});
  const [settings, setSettings] = useState({});
  const [logs, setLogs] = useState([]);
  const [refreshing, setRefreshing] = useState(false);
  const toast = useToast();
  const autoRefreshRef = useRef(null);

  const addLog = useCallback((message, type = 'info') => {
    const time = new Date().toLocaleTimeString();
    setLogs(prev => [...prev, { id: ++logIdCounter, time, type, message }]);
  }, []);

  const refreshAll = useCallback(async () => {
    setRefreshing(true);
    try {
      const [jointData, profileData] = await Promise.all([
        api.getJoints(),
        api.getProfiles(),
      ]);
      const settingsData = await api.getSettings();
      setJoints(jointData.joints || {});
      setBackend(jointData.backend || 'unknown');
      setEmergencyStopped(Boolean(jointData.emergency_stopped));
      setPoses(profileData.poses || {});
      setSettings(settingsData || {});
      setConnected(true);
    } catch (err) {
      setConnected(false);
      addLog(`Connection failed: ${err.message}`, 'error');
    } finally {
      setRefreshing(false);
    }
  }, [addLog]);

  // Initial load
  useEffect(() => {
    refreshAll().then(() => addLog('Web UI connected', 'success'));
  }, [refreshAll, addLog]);

  // Auto-refresh every 5 seconds
  useEffect(() => {
    autoRefreshRef.current = setInterval(() => {
      refreshAll();
    }, 5000);
    return () => clearInterval(autoRefreshRef.current);
  }, [refreshAll]);

  // Wrap toast to also add log
  const toastWithLog = {
    success: (msg) => { toast.success(msg); addLog(msg, 'success'); },
    error: (msg) => { toast.error(msg); addLog(msg, 'error'); },
    warning: (msg) => { toast.warning(msg); addLog(msg, 'warning'); },
    info: (msg) => { toast.info(msg); addLog(msg, 'info'); },
  };

  const handleEmergencyStop = useCallback(async () => {
    if (stoppingEmergency || emergencyStopped) return;
    if (!connected) {
      toastWithLog.warning('Cannot activate E-Stop while backend is disconnected');
      return;
    }
    setStoppingEmergency(true);
    try {
      const result = await api.emergencyStop();
      setEmergencyStopped(Boolean(result.emergency_stopped));
      toastWithLog.warning(result.message || 'Emergency stop activated');
      await refreshAll();
    } catch (err) {
      toastWithLog.error(`Emergency stop failed: ${err.message}`);
    } finally {
      setStoppingEmergency(false);
    }
  }, [connected, emergencyStopped, refreshAll, stoppingEmergency, toastWithLog]);

  const handleEmergencyReset = useCallback(async () => {
    if (stoppingEmergency || !emergencyStopped) return;
    setStoppingEmergency(true);
    try {
      const result = await api.emergencyReset();
      setEmergencyStopped(Boolean(result.emergency_stopped));
      toastWithLog.success(result.message || 'Emergency stop cleared');
      await refreshAll();
    } catch (err) {
      toastWithLog.error(`Emergency reset failed: ${err.message}`);
    } finally {
      setStoppingEmergency(false);
    }
  }, [emergencyStopped, refreshAll, stoppingEmergency, toastWithLog]);

  return (
    <div className="app">
      <Header
        activeTab={activeTab}
        onTabChange={setActiveTab}
        connected={connected}
        backend={backend}
        onRefresh={refreshAll}
        refreshing={refreshing}
        emergencyStopped={emergencyStopped}
        stoppingEmergency={stoppingEmergency}
        onEmergencyStop={handleEmergencyStop}
        onEmergencyReset={handleEmergencyReset}
      />

      {emergencyStopped && (
        <div className="emergency-banner" role="status" aria-live="assertive">
          <strong>EMERGENCY STOP ACTIVE</strong>
          <span>Movement locked — press Reset E-Stop to resume.</span>
        </div>
      )}

      <main className="app-content">
        {activeTab === 'dashboard' && (
          <Dashboard
            joints={joints}
            onRefresh={refreshAll}
            toast={toastWithLog}
            emergencyStopped={emergencyStopped}
          />
        )}
        {activeTab === 'simulation' && (
          <SimulationPanel />
        )}
        {activeTab === 'poses' && (
          <PosesPanel
            poses={poses}
            onRefresh={refreshAll}
            toast={toastWithLog}
            emergencyStopped={emergencyStopped}
          />
        )}
        {activeTab === 'calibration' && (
          <CalibrationPanel
            joints={joints}
            onRefresh={refreshAll}
            toast={toastWithLog}
            emergencyStopped={emergencyStopped}
            settings={settings}
          />
        )}
        {activeTab === 'logs' && (
          <LogsPanel logs={logs} />
        )}
        {activeTab === 'pwm' && (
          <PwmMonitorPanel toast={toastWithLog} />
        )}
      </main>

      <footer className="app-footer">
        <span>{Object.keys(joints).length} joints</span>
        <span className="footer-dot">·</span>
        <span>{Object.keys(poses).length} poses</span>
      </footer>

      <ToastContainer toasts={toast.toasts} onRemove={toast.removeToast} />
    </div>
  );
}
