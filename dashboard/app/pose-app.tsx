"use client";
import { useCallback, useEffect, useMemo, useState } from "react";
import { Activity, Camera, ChartColumn, FileText, History, Home, LogOut, MonitorPlay, ScanLine } from "lucide-react";
import { AccessScreen } from "./access-screen";
import { LiveMonitor } from "./live-monitor";
import { client } from "./transfer";
import { labels, metrics, Session, Stats, title } from "./monitor-types";
import { exportCsv, exportPdf } from "./reports";
import "./pose.css";

const nav = [
  ["Home", Home], ["Dashboard", Activity], ["Live monitoring", MonitorPlay],
  ["Analytics", ChartColumn], ["Sessions", History], ["Reports", FileText], ["Model insights", ScanLine],
] as const;
function Numbers({ stats }: { stats?: Stats }) {
  return <div className="number-grid">{Object.entries(metrics(stats)).map(([k,v]) =>
    <section className="panel number" key={k}><span>{k}</span><strong>{v}</strong></section>)}</div>;
}
function Analytics({ stats }: { stats?: Stats }) {
  if (!stats?.frames) return <section className="panel">No processed frames yet.</section>;
  const max = Math.max(1, ...Object.values(stats.counts));
  return <div className="stack">
    <section className="panel"><h2>Posture distribution</h2>
      {labels.map(k => <div className="bar-row" key={k}><span>{title(k)}</span>
        <div className="bar-track"><i style={{ width: (stats.counts[k] || 0) / max * 100 + "%" }} /></div>
        <strong>{stats.counts[k] || 0}</strong></div>)}
    </section>
    <section className="panel"><h2>Posture trends over time</h2><p>Person-frame classifications per five-second interval.</p>
      <div className="table-wrap"><table><thead><tr><th>Time</th><th>Detections</th>
        {labels.map(k => <th key={k}>{title(k)}</th>)}</tr></thead><tbody>
        {stats.timeline.map(b => <tr key={b.second}><td>{b.second}s</td><td>{b.people}</td>
          {labels.map(k => <td key={k}>{b.counts[k] || 0}</td>)}</tr>)}</tbody></table></div>
    </section>
  </div>;
}
function Insights() {
  const [smooth, toggle] = useState(true);
  const raw = ["Writing","Writing","Hand raising","Writing","Writing","Hand raising","Hand raising","Hand raising"];
  const stable = ["Writing","Writing","Writing","Writing","Writing","Writing","Hand raising","Hand raising"];
  return <div className="stack">
    <section className="panel"><h2>How the pipeline works</h2>
      <ol><li>YOLOv8 Pose detects people and visible joints.</li>
        <li>Track-local quality checks flag missing joints and overlapping boxes.</li>
        <li>The existing classifier uses 14 geometric features when sufficient joints are visible.</li>
        <li>Temporal filtering combines evidence across frames to stabilize labels.</li></ol>
      <p>Labels describe the model’s geometry-based classes. They cannot establish attention, intent or identity.</p>
    </section>
    <section className="panel"><h2>Prediction stability example</h2>
      <p>Illustrative sequence showing how a brief change can be suppressed. Actual filtering uses confidence and track history.</p>
      <button onClick={() => toggle(!smooth)}>{smooth ? "Show raw example" : "Show smoothed example"}</button>
      <div className="sequence">{(smooth ? stable : raw).map((v,i) => <span key={i}>{i+1}<b>{v}</b></span>)}</div>
      <h3>Occlusion handling</h3><p>Missing joints are masked. Insufficient visibility can suppress a classification while the person remains visible as a detection.</p>
    </section>
  </div>;
}
export function PoseApp() {
  const [token, auth] = useState("");
  const [login, showLogin] = useState(false);
  const [page, go] = useState("Home");
  const [sessions, setSessions] = useState<Session[]>([]);
  const [selected, select] = useState("");
  const [compare, compareWith] = useState("");
  const [current, update] = useState<Stats>();
  const [error, report] = useState("");
  const [offset, setOffset] = useState(0);
  const exit = useCallback(() => { auth(""); showLogin(false); go("Home"); setSessions([]); update(undefined); }, []);
  const api = useMemo(() => client(token, exit), [token, exit]);
  const refresh = useCallback(() => {
    if (!token) return;
    api<Session[]>("monitoring/sessions?page=" + offset).then(rows => {
      setSessions(rows); report("");
    }).catch(e => report(e.message));
  }, [api, token, offset]);
  useEffect(() => { refresh(); }, [refresh]);
  const session = sessions.find(s => s.id === selected) || sessions[0];
  const other = sessions.find(s => s.id === compare);
  const stats = current || session?.stats;
  function navigate(next: string) {
    if (page === "Live monitoring" && next !== page) {
      update(undefined);
      setTimeout(refresh, 1500);
    }
    go(next);
  }
  function finished() { update(undefined); refresh(); }
  if (login && !token) return <AccessScreen initialMessage="" onLogin={t => { auth(t); showLogin(false); go("Dashboard"); }} />;
  return <div className="pose-shell">
    <header className="pose-header"><button className="brand" onClick={() => navigate("Home")}><Activity /> PoseIntel</button>
      {token ? <button onClick={exit}><LogOut size={16} /> Sign out</button> :
        <button className="primary" onClick={() => showLogin(true)}>Sign in</button>}</header>
    <div className="pose-layout">
      <nav className="pose-nav">{nav.filter(([n]) => token || n === "Home" || n === "Model insights").map(([n, Icon]) =>
        <button key={n} aria-current={page === n ? "page" : undefined} onClick={() => navigate(n)}><Icon size={18} />{n}</button>)}</nav>
      <main className="pose-main">
        {error && <p role="alert">{error} <button onClick={refresh}>Retry</button></p>}
        {page === "Home" && <section className="hero"><div className="eyebrow">Classroom pose analytics</div>
          <h1>PoseIntel</h1><p>Observe classroom posture patterns with multi-person pose detection, occlusion handling and temporal smoothing.</p>
          <div className="actions"><button className="primary" onClick={() => token ? go("Live monitoring") : showLogin(true)}>
            <Camera size={17} /> {token ? "Open monitoring" : "Sign in to monitor"}</button>
            <button onClick={() => go("Model insights")}>Explore model insights</button></div>
          <div className="feature-grid">{[["Multi-person detection","Boxes and visible pose keypoints for each person."],
            ["Occlusion handling","Visibility checks flag partially observed poses."],
            ["Temporal smoothing","Track history helps stabilize predictions."]].map(([a,b]) =>
            <section className="panel" key={a}><h2>{a}</h2><p>{b}</p></section>)}</div>
        </section>}
        {page === "Dashboard" && <><h1>Dashboard</h1><p>{current ? "Current monitoring session" : session ? "Latest session · " + session.name : "No sessions yet"}</p>
          <Numbers stats={stats} /></>}
        {page === "Live monitoring" && <><h1>Live monitoring</h1><p>Use a classroom video or webcam to run the existing pose model.</p>
          <LiveMonitor token={token} onStats={update} onFinish={finished} /></>}
        {page === "Analytics" && <><h1>Analytics</h1><p>{session?.name || "Session statistics"}</p>
          <SessionPicker sessions={sessions} selected={session?.id || ""} select={id => { select(id); update(undefined); }} />
          <Numbers stats={session?.stats} /><Analytics stats={session?.stats} /></>}
        {page === "Sessions" && <><h1>Session history</h1>
          <SessionPicker sessions={sessions} selected={session?.id || ""} select={select} />
          {session && <><Numbers stats={session.stats} /><Analytics stats={session.stats} /></>}
          <section className="panel"><h2>Compare sessions</h2><SessionPicker sessions={sessions.filter(s => s.id !== session?.id)}
            selected={compare} select={compareWith} />{other && session && <table><thead><tr><th>Metric</th><th>{session.name}</th><th>{other.name}</th></tr></thead>
              <tbody>{Object.entries(metrics(session.stats)).map(([k,v]) => <tr key={k}><td>{k}</td><td>{v}</td><td>{metrics(other.stats)[k as keyof ReturnType<typeof metrics>]}</td></tr>)}</tbody></table>}</section>
          <div className="actions"><button disabled={!offset} onClick={() => setOffset(offset-1)}>Previous</button>
            <button disabled={sessions.length < 50} onClick={() => setOffset(offset+1)}>Next</button></div></>}
        {page === "Reports" && <><h1>Reports</h1><section className="panel"><h2>Export session analytics</h2>
          <SessionPicker sessions={sessions} selected={session?.id || ""} select={select} />
          <div className="actions"><button className="primary" disabled={!session} onClick={() => session && exportCsv(session)}>Export CSV</button>
            <button disabled={!session} onClick={() => session && exportPdf(session)}>Export PDF</button></div></section></>}
        {page === "Model insights" && <><h1>Model insights</h1><Insights /></>}
      </main>
    </div>
  </div>;
}
function SessionPicker({ sessions, selected, select }: { sessions: Session[]; selected: string; select: (id: string) => void }) {
  return <label className="session-picker">Session<select value={selected} onChange={e => select(e.target.value)}>
    <option value="">Select a session</option>
    {sessions.map(s => <option key={s.id} value={s.id}>{s.name} · {new Date(s.createdAt).toLocaleString()} · {s.status}</option>)}
  </select></label>;
}
