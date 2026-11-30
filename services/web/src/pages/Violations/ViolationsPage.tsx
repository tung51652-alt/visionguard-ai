import { useCallback, useEffect, useMemo, useState } from 'react';
import { ApiError, camerasApi, violationsApi, type Camera, type EvidenceUrls, type Violation } from '@/lib';
import { ppeViolationLabels, severityLabels, violationTypeLabels } from '@/constants/labels';
import styles from './ViolationsPage.module.css';
import useAlertsRealtime from '@/hooks/useAlertsRealtime';

const evidenceStatusLabels: Record<string, string> = {
  PROCESSING: 'Processing',
  FAILED: 'Failed',
  READY: 'View',
};

export default function ViolationsPage() {
  const [logs, setLogs] = useState<Violation[]>([]);
  const [cameras, setCameras] = useState<Camera[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [search, setSearch] = useState('');
  const [severity, setSeverity] = useState('all');
  const [selected, setSelected] = useState<Violation | null>(null);
  const [evidence, setEvidence] = useState<EvidenceUrls | null>(null);
  const [evidenceError, setEvidenceError] = useState('');
  const [videoError, setVideoError] = useState('');

  const load = useCallback(async () => {
    setError('');
    try {
      const [nextLogs, nextCameras] = await Promise.all([violationsApi.list('?limit=200'), camerasApi.list()]);
      setLogs(nextLogs); setCameras(nextCameras);
    } catch (reason) { setError(reason instanceof ApiError ? reason.message : 'Could not load alerts.'); }
    finally { setLoading(false); }
  }, []);

  useEffect(() => { void load(); }, [load]);
  useAlertsRealtime(load);
  const loadEvidence = useCallback(async (violation: Violation) => {
    setEvidenceError('');
    setVideoError('');
    try { setEvidence(await violationsApi.evidence(violation.id)); }
    catch (reason) { setEvidenceError(reason instanceof ApiError ? reason.message : 'Could not load evidence.'); }
  }, []);

  useEffect(() => {
    if (!selected || selected.evidence_status !== 'READY') { setEvidence(null); return; }
    void loadEvidence(selected);
  }, [loadEvidence, selected]);

  const cameraMap = useMemo(() => new Map(cameras.map(camera => [camera.id, camera])), [cameras]);
  const filtered = logs.filter(log => {
    const camera = cameraMap.get(log.camera_id);
    const haystack = `${violationTypeLabels[log.violation_type] || log.violation_type} ${camera?.name || ''} ${log.track_id}`.toLowerCase();
    return haystack.includes(search.toLowerCase()) && (severity === 'all' || log.severity_level === severity);
  });

  if (loading) return <div className={styles.emptyState}>Loading alerts...</div>;
  return <div>
    <div className={styles.topBar}>
      <div className={`input-group ${styles.searchField}`}><label className="input-label" htmlFor="alert-search">Search alerts</label><div className="input-wrapper"><span className="material-symbols-outlined input-icon">search</span><input id="alert-search" className="input-field" value={search} onChange={e => setSearch(e.target.value)} placeholder="Camera, violation type or track ID" /></div></div>
      <div><label className="input-label" htmlFor="severity">Severity</label><select id="severity" className={styles.filterSelect} value={severity} onChange={e => setSeverity(e.target.value)}><option value="all">All</option>{Object.entries(severityLabels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></div>
    </div>
    {error && <div className={styles.emptyState} role="alert">{error} <button onClick={() => void load()}>Retry</button></div>}
    <div className={styles.tableContainer}><table className={styles.table}><thead><tr><th className={styles.th}>ID</th><th className={styles.th}>Time</th><th className={styles.th}>Camera</th><th className={styles.th}>Alert</th><th className={styles.th}>Severity</th><th className={`${styles.th} ${styles.actionsCell}`}>Evidence</th></tr></thead>
      <tbody>{filtered.map(log => <tr key={log.id} className={styles.tr}><td className={`${styles.td} ${styles.violationTitle}`}>#{log.id}</td><td className={`${styles.td} tabular-nums`}>{new Date(log.detected_time).toLocaleString('en-GB')}</td><td className={styles.td}>{cameraMap.get(log.camera_id)?.name || `Camera ${log.camera_id}`}<small className={styles.track}>Track {log.track_id}</small></td><td className={styles.td}>{violationTypeLabels[log.violation_type] || log.violation_type}{log.violation_codes?.length ? <small className={styles.track}>{log.violation_codes.map(code => ppeViolationLabels[code] || code).join(', ')}</small> : null}</td><td className={styles.td}><span className={`badge ${log.severity_level === 'CRITICAL' || log.severity_level === 'DANGER' ? 'badge-danger' : 'badge-warning'}`}>{severityLabels[log.severity_level] || log.severity_level}</span></td><td className={`${styles.td} ${styles.actionsCell}`}><button className="btn btn-outline" onClick={() => setSelected(log)}>{evidenceStatusLabels[log.evidence_status] || log.evidence_status}</button></td></tr>)}
      {!filtered.length && <tr><td colSpan={6} className={styles.emptyState}>No matching alerts.</td></tr>}</tbody></table></div>
    {selected && <div className={styles.modal} role="dialog" aria-modal="true"><div className={styles.dialog}><div className={styles.dialogHeader}><h3>Alert #{selected.id}</h3><button onClick={() => setSelected(null)} aria-label="Close"><span className="material-symbols-outlined">close</span></button></div>
      <div className={styles.evidence}>{evidence?.video_url ? <div className={styles.videoEvidence}><video key={evidence.video_url} src={evidence.video_url} controls preload="metadata" playsInline onError={() => setVideoError('This video could not play. Refresh the video link and try again.')} />{videoError && <div className={styles.mediaError} role="alert"><p>{videoError}</p><button className="btn btn-outline" onClick={() => void loadEvidence(selected)}>Refresh video link</button></div>}</div> : evidence?.image_url ? <img src={evidence.image_url} alt={`Evidence for alert ${selected.id}`} /> : selected.evidence_status === 'PROCESSING' ? <p>Evidence is processing.</p> : <p>{evidenceError || 'No evidence available.'}</p>}{evidence?.video_url && evidence.image_url && <details className={styles.thumbnail}><summary>View snapshot from the alert</summary><img src={evidence.image_url} alt={`Snapshot for alert ${selected.id}`} /></details>}</div>
      <dl className={styles.details}><div><dt>Type</dt><dd>{violationTypeLabels[selected.violation_type] || selected.violation_type}</dd></div><div><dt>Camera</dt><dd>{cameraMap.get(selected.camera_id)?.name || selected.camera_id}</dd></div><div><dt>Track ID</dt><dd>{selected.track_id}</dd></div><div><dt>Time</dt><dd>{new Date(selected.detected_time).toLocaleString('en-GB')}</dd></div>{selected.confidence != null && <div><dt>Confidence</dt><dd>{(selected.confidence * 100).toFixed(1)}%</dd></div>}</dl>
    </div></div>}
  </div>;
}
