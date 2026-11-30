import styles from './HelpPage.module.css';

export default function HelpPage() {
  return <div className={`${styles.card} glass-panel`}><div className={styles.title}><span className="material-symbols-outlined text-primary">help</span>User guide</div><div className={styles.content}>
    <section className={styles.faqItem}><h4 className={styles.question}>Add a camera or video</h4><p className={styles.answer}>Open Cameras, select Add source, and enter a unique camera key and a USB, RTSP, HTTP or video file source. Start the engine with the same camera ID to bring the source online.</p></section>
    <section className={styles.faqItem}><h4 className={styles.question}>Enable detection and check its status</h4><p className={styles.answer}>Use the PPE, Fall or Zone switches on the camera card. Pending means the engine has yet to confirm the settings. Applied means the settings are in use.</p></section>
    <section className={styles.faqItem}><h4 className={styles.question}>Draw a restricted zone</h4><p className={styles.answer}>Select Manage restricted zones, click at least three points on the frame, then save. You can edit, enable, disable or remove a zone while the engine is running.</p></section>
    <section className={styles.faqItem}><h4 className={styles.question}>Review alerts and evidence</h4><p className={styles.answer}>Open Violations to filter alerts. Select View to open available evidence. Processing means the image or video is still being prepared.</p></section>
  </div></div>;
}
