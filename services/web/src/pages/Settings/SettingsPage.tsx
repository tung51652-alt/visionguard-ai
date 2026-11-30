import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import useTheme from '@/hooks/useTheme';
import { getMe, logout, type CurrentUser } from '@/lib';
import styles from './SettingsPage.module.css';

export default function SettingsPage() {
  const { theme, setTheme } = useTheme();
  const navigate = useNavigate();
  const [user, setUser] = useState<CurrentUser | null>(null);
  useEffect(() => { getMe().then(setUser).catch(() => setUser(null)); }, []);
  const signOut = () => { logout(); navigate('/login', {replace:true}); };
  return <div style={{display:'flex', flexDirection:'column', gap:24}}>
    <section className={`${styles.card} glass-panel`}><div className={styles.title}><span className="material-symbols-outlined text-primary">account_circle</span>Account</div>{user ? <div><p><strong>{user.gmail}</strong></p><p style={{fontSize:13,color:'var(--on-surface-variant)'}}>Account role: {user.role}</p></div> : <p>Could not load account details.</p>}<button className="btn btn-outline" onClick={signOut}>Sign out</button></section>
    <section className={`${styles.card} glass-panel`}><div className={styles.title}><span className="material-symbols-outlined text-primary">palette</span>Appearance</div><p style={{fontSize:13,color:'var(--on-surface-variant)'}}>Choose a theme for the monitoring console.</p><div className={styles.themeSelector}><button className={`${styles.themeOption} ${theme === 'light' ? styles.themeOptionActive : ''}`} onClick={() => setTheme('light')}><span className="material-symbols-outlined text-3xl">light_mode</span><span className={styles.themeName}>Light</span></button><button className={`${styles.themeOption} ${theme === 'dark' ? styles.themeOptionActive : ''}`} onClick={() => setTheme('dark')}><span className="material-symbols-outlined text-3xl">dark_mode</span><span className={styles.themeName}>Dark</span></button></div></section>
    <section className={`${styles.card} glass-panel`}><div className={styles.title}><span className="material-symbols-outlined text-primary">info</span>MVP features</div><p style={{fontSize:13,lineHeight:1.6,color:'var(--on-surface-variant)'}}>Evidence storage and retention follow the deployment settings. Email and SMS alerts and advanced reports are unavailable in this release.</p></section>
  </div>;
}
