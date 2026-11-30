import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiError, camerasApi, type Camera } from '@/lib';
import { CameraLiveFrame } from '@/components';
import styles from './CamerasPage.module.css';
import ZoneEditor from './ZoneEditor';

const blankCamera = { name: '', camera_key: '', source: '', location_desc: '' };

export default function CamerasPage() {
  const [cameras, setCameras] = useState<Camera[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [showAdd, setShowAdd] = useState(false);
  const [form, setForm] = useState(blankCamera);
  const [saving, setSaving] = useState(false);
  const [overlay, setOverlay] = useState(true);
  const [zoneCamera, setZoneCamera] = useState<Camera | null>(null);
  const [zoomCamera, setZoomCamera] = useState<Camera | null>(null);
  const [editingCamera, setEditingCamera] = useState<Camera | null>(null);
  const [pendingToggles, setPendingToggles] = useState<Set<string>>(() => new Set());
  const pendingTogglesRef = useRef(new Set<string>());
  const cameraMutationVersion = useRef(0);

  const load = useCallback(async () => {
    const versionAtStart = cameraMutationVersion.current;
    setError('');
    try {
      const data = await camerasApi.list();
      // Ignore a polling response that began before a model mutation. Without
      // this guard a slow GET can repaint a switch with its previous value.
      if (versionAtStart !== cameraMutationVersion.current) return;
      setCameras(data);
      setZoomCamera(current => current ? data.find(item => item.id === current.id) ?? null : null);
      setZoneCamera(current => current ? data.find(item => item.id === current.id) ?? null : null);
    }
    catch (reason) { setError(reason instanceof ApiError ? reason.message : 'Could not load cameras.'); }
    finally { setLoading(false); }
  }, []);

  useEffect(() => {
    void load();
    const timer = window.setInterval(() => void load(), 3000);
    return () => window.clearInterval(timer);
  }, [load]);

  const toggle = async (camera: Camera, field: 'ppe_enabled' | 'fall_enabled' | 'zone_enabled') => {
    const pendingKey = `${camera.id}:${field}`;
    if (pendingTogglesRef.current.has(pendingKey)) return;
    pendingTogglesRef.current.add(pendingKey);
    cameraMutationVersion.current += 1;
    setPendingToggles(new Set(pendingTogglesRef.current));
    setError('');
    try {
      // PATCH only the switch the operator touched. Sending all three values
      // lets an older render overwrite another switch during rapid clicks.
      const updated = await camerasApi.models(camera.id, { [field]: !camera[field] });
      cameraMutationVersion.current += 1;
      setCameras(items => items.map(item => item.id === updated.id ? updated : item));
    } catch (reason) { setError(reason instanceof ApiError ? reason.message : 'Could not update the model settings.'); }
    finally {
      pendingTogglesRef.current.delete(pendingKey);
      setPendingToggles(new Set(pendingTogglesRef.current));
    }
  };

  const create = async (event: React.FormEvent) => {
    event.preventDefault();
    setSaving(true);
    setError('');
    try {
      const input = editingCamera && !form.source ? {name: form.name, camera_key: form.camera_key, location_desc: form.location_desc} : form;
      const saved = editingCamera
        ? await camerasApi.update(editingCamera.id, input)
        : await camerasApi.create(form);
      setCameras(items => editingCamera ? items.map(item => item.id === saved.id ? saved : item) : [...items, saved]);
      setForm(blankCamera);
      setEditingCamera(null);
      setShowAdd(false);
    } catch (reason) { setError(reason instanceof ApiError ? reason.message : 'Could not save the camera.'); }
    finally { setSaving(false); }
  };

  const remove = async (camera: Camera) => {
    if (!window.confirm(`Remove source "${camera.name}"? Alert history will be kept.`)) return;
    try {
      await camerasApi.remove(camera.id);
      setCameras(items => items.filter(item => item.id !== camera.id));
    } catch (reason) { setError(reason instanceof ApiError ? reason.message : 'Could not remove the camera.'); }
  };

  if (loading) return <div className={styles.state}>Loading camera sources...</div>;

  return <div className={styles.page}>
    <div className={styles.toolbar}>
      <div><h2>Camera sources</h2><p>{cameras.length} configured sources</p></div>
      <div className={styles.toolbarActions}><button className="btn btn-outline" onClick={() => setOverlay(value => !value)}>{overlay ? 'Hide overlay' : 'Show overlay'}</button><button className="btn btn-primary" onClick={() => setShowAdd(true)}>Add source</button></div>
    </div>
    {error && <div className={styles.error} role="alert">{error} <button onClick={() => void load()}>Retry</button></div>}
    {cameras.length === 0 ? <div className={styles.state}>No sources yet. Add a USB camera, RTSP or HTTP stream, or video file to get started.</div> :
      <div className={styles.grid}>{cameras.map(camera => <article className={styles.card} key={camera.id}>
        <div className={styles.preview} onClick={() => setZoomCamera(camera)} role="button" tabIndex={0} aria-label={`Enlarge ${camera.name}`}>
          <CameraLiveFrame camera={camera} overlay={overlay} />
          <span className={`${styles.status} ${camera.status === 'ONLINE' ? styles.online : ''}`}>{camera.status}</span>
        </div>
        <div className={styles.body}>
          <div className={styles.title}><div><h3>{camera.name}</h3><p>{camera.location_desc || camera.camera_key}</p></div><div className={styles.iconActions}><button aria-label={`Edit ${camera.name}`} onClick={() => {setEditingCamera(camera);setForm({name:camera.name,camera_key:camera.camera_key,source:'',location_desc:camera.location_desc || ''});setShowAdd(true);}}><span className="material-symbols-outlined">edit</span></button><button aria-label={`Remove ${camera.name}`} onClick={() => void remove(camera)}><span className="material-symbols-outlined">delete</span></button></div></div>
          <dl className={styles.metrics}><div><dt>FPS</dt><dd>{camera.processing_fps?.toFixed(1) ?? '-'}</dd></div><div><dt>Latency</dt><dd>{camera.latency_ms ? `${camera.latency_ms.toFixed(0)} ms` : '-'}</dd></div><div><dt>Config</dt><dd>{camera.config_status}</dd></div></dl>
          <div className={styles.toggles}>
            {(['ppe_enabled', 'fall_enabled', 'zone_enabled'] as const).map(field => { const pendingKey = `${camera.id}:${field}`; return <label key={field}><input type="checkbox" checked={camera[field]} disabled={pendingToggles.has(pendingKey)} onChange={() => void toggle(camera, field)} /><span>{field.split('_')[0].toUpperCase()}{pendingToggles.has(pendingKey) ? '…' : ''}</span></label>; })}
          </div>
          <button className="btn btn-outline" onClick={() => setZoneCamera(camera)}>Manage restricted zones</button>
          {camera.config_error && <p className={styles.configError}>{camera.config_error}</p>}
        </div>
      </article>)}</div>}
    {showAdd && <div className={styles.modal} role="dialog" aria-modal="true"><form className={styles.form} onSubmit={create}>
      <div className={styles.formHeader}><h3>{editingCamera ? 'Edit source' : 'Add source'}</h3><button type="button" onClick={() => {setShowAdd(false);setEditingCamera(null);setForm(blankCamera);}} aria-label="Close"><span className="material-symbols-outlined">close</span></button></div>
      <label>Name<input required value={form.name} onChange={e => setForm({...form, name:e.target.value})} /></label>
      <label>Camera key<input required value={form.camera_key} onChange={e => setForm({...form, camera_key:e.target.value})} /></label>
      <label>Source<input required={!editingCamera} value={form.source} onChange={e => setForm({...form, source:e.target.value})} placeholder={editingCamera ? 'Leave blank to keep the current source' : '0, rtsp://..., http://..., or file.mp4'} /></label>
      <label>Location<input value={form.location_desc} onChange={e => setForm({...form, location_desc:e.target.value})} /></label>
      <div className={styles.actions}><button type="button" className="btn btn-outline" onClick={() => {setShowAdd(false);setEditingCamera(null);setForm(blankCamera);}}>Cancel</button><button disabled={saving} className="btn btn-primary">{saving ? 'Saving...' : 'Save source'}</button></div>
    </form></div>}
    {zoneCamera && <ZoneEditor camera={zoneCamera} onClose={() => setZoneCamera(null)} />}
    {zoomCamera && <div className={styles.modal} role="dialog" aria-modal="true"><div className={styles.liveDialog}><div className={styles.formHeader}><div><h3>{zoomCamera.name}</h3><p>{zoomCamera.location_desc || zoomCamera.camera_key}</p></div><button onClick={() => setZoomCamera(null)} aria-label="Close"><span className="material-symbols-outlined">close</span></button></div><div className={styles.fullFrame}><CameraLiveFrame camera={zoomCamera} overlay={overlay} /></div><dl className={styles.metrics}><div><dt>FPS</dt><dd>{zoomCamera.processing_fps?.toFixed(1) ?? '-'}</dd></div><div><dt>Latency</dt><dd>{zoomCamera.latency_ms?.toFixed(0) ?? '-'} ms</dd></div><div><dt>Last frame</dt><dd>{zoomCamera.last_frame_at ? new Date(zoomCamera.last_frame_at).toLocaleTimeString('en-GB') : '-'}</dd></div></dl></div></div>}
  </div>;
}
