import { useCallback, useEffect, useState } from 'react';
import { ApiError, zonesApi, type Camera, type Zone } from '@/lib';
import { CameraLiveFrame } from '@/components';
import styles from './CamerasPage.module.css';

export default function ZoneEditor({camera, onClose}:{camera:Camera; onClose:()=>void}) {
  const [zones, setZones] = useState<Zone[]>([]);
  const [name, setName] = useState('Restricted zone');
  const [points, setPoints] = useState<number[][]>([]);
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);
  const [editing, setEditing] = useState<Zone | null>(null);
  const load = useCallback(() => zonesApi.list(camera.id).then(setZones).catch(reason => setError(reason instanceof ApiError ? reason.message : 'Could not load zones.')), [camera.id]);
  useEffect(() => { void load(); }, [load]);

  const addPoint = (event: React.MouseEvent<HTMLDivElement>) => {
    const bounds = event.currentTarget.getBoundingClientRect();
    setPoints(current => [...current, [Number(((event.clientX - bounds.left) / bounds.width).toFixed(4)), Number(((event.clientY - bounds.top) / bounds.height).toFixed(4))]]);
  };
  const save = async () => {
    if (points.length < 3) { setError('Select at least three points to draw a zone.'); return; }
    setSaving(true); setError('');
    try {
      if (editing) await zonesApi.update(editing, {name, polygon_json: points});
      else await zonesApi.create(camera.id, name, points);
      setPoints([]); setEditing(null); setName('Restricted zone'); await load();
    }
    catch (reason) { setError(reason instanceof ApiError ? reason.message : 'Could not save the zone.'); }
    finally { setSaving(false); }
  };
  const toggle = async (zone: Zone) => { try { await zonesApi.update(zone, {is_active: !zone.is_active}); await load(); } catch { setError('Could not update the zone.'); } };
  const remove = async (zone: Zone) => { if (!window.confirm(`Remove zone "${zone.name}"?`)) return; try { await zonesApi.remove(zone.id); await load(); } catch { setError('Could not remove the zone.'); } };

  const polygon = points.map(point => `${point[0] * 100},${point[1] * 100}`).join(' ');
  return <div className={styles.modal} role="dialog" aria-modal="true"><div className={styles.zoneDialog}>
    <div className={styles.formHeader}><div><h3>Zone: {camera.name}</h3><p>Click the frame to place points in order and draw a restricted zone.</p></div><button onClick={onClose} aria-label="Close"><span className="material-symbols-outlined">close</span></button></div>
    {error && <p className={styles.configError} role="alert">{error}</p>}
    <div className={styles.zoneCanvas} onClick={addPoint} role="button" tabIndex={0} aria-label="Zone drawing area">
      <CameraLiveFrame camera={camera} overlay={false} className={styles.zoneFrame} />
      <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true"><polygon points={polygon} /><g>{points.map((point,index) => <circle key={index} cx={point[0]*100} cy={point[1]*100} r="1.5" />)}</g></svg>
      {!points.length && <span className={styles.zoneHint}>Click to place the first point</span>}
    </div>
    <div className={styles.zoneActions}><label>Zone name<input value={name} onChange={e => setName(e.target.value)} /></label><button className="btn btn-outline" onClick={() => {setPoints([]);setEditing(null);}}>Redraw</button><button className="btn btn-primary" disabled={saving || points.length < 3} onClick={() => void save()}>{saving ? 'Saving...' : editing ? 'Update zone' : 'Save zone'}</button></div>
    <div className={styles.zoneList}>{zones.map(zone => <div key={zone.id}><span><strong>{zone.name}</strong><small>{zone.polygon_json.length} points, {zone.is_active ? 'enabled' : 'disabled'}</small></span><button className="btn btn-outline" onClick={() => {setEditing(zone);setName(zone.name);setPoints(zone.polygon_json);}}>Edit</button><button className="btn btn-outline" onClick={() => void toggle(zone)}>{zone.is_active ? 'Disable' : 'Enable'}</button><button className="btn btn-outline" onClick={() => void remove(zone)}>Remove</button></div>)}{!zones.length && <p>This camera has no zones yet.</p>}</div>
  </div></div>;
}
