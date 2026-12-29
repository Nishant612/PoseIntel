"use client";
import { useEffect, useRef, useState } from "react";
import { labels, Prediction, Stats, title } from "./monitor-types";

const edges = [
  ["nose","left_shoulder"], ["nose","right_shoulder"],
  ["left_shoulder","right_shoulder"], ["left_shoulder","left_elbow"],
  ["left_elbow","left_wrist"], ["right_shoulder","right_elbow"],
  ["right_elbow","right_wrist"], ["left_shoulder","left_hip"],
  ["right_shoulder","right_hip"], ["left_hip","right_hip"],
];
function socketUrl() {
  if (process.env.NEXT_PUBLIC_WS_URL) return process.env.NEXT_PUBLIC_WS_URL;
  return (location.protocol === "https:" ? "wss://" : "ws://") + location.hostname + ":3000/live";
}
export function LiveMonitor({ token, onStats, onFinish }: {
  token: string; onStats: (s: Stats) => void; onFinish: () => void;
}) {
  const video = useRef<HTMLVideoElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const socket = useRef<WebSocket | null>(null);
  const stream = useRef<MediaStream | null>(null);
  const url = useRef("");
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const inFlight = useRef(false);
  const stopping = useRef(false);
  const ready = useRef(false);
  const captured = useRef("");
  const [displayFrame, showFrame] = useState("");
  const [source, choose] = useState<"video" | "webcam">("video");
  const [file, select] = useState<File>();
  const [name, rename] = useState("Classroom session");
  const [running, run] = useState(false);
  const [prediction, predict] = useState<Prediction>();
  const [message, report] = useState("");
  const [ratio, setRatio] = useState("16 / 9");
  function cleanup() {
    clearTimeout(timer.current);
    const ws = socket.current; socket.current = null;
    if (ws) { ws.onclose = null; ws.onmessage = null; ws.close(); }
    stream.current?.getTracks().forEach(t => t.stop()); stream.current = null;
    if (video.current) { video.current.pause(); video.current.srcObject = null; video.current.removeAttribute("src"); video.current.load(); }
    if (url.current) URL.revokeObjectURL(url.current);
    url.current = ""; run(false); showFrame("");
    inFlight.current = false; stopping.current = false; ready.current = false;
  }
  useEffect(() => () => {
    clearTimeout(timer.current);
    socket.current?.close();
    stream.current?.getTracks().forEach(t => t.stop());
    if (url.current) URL.revokeObjectURL(url.current);
  }, []);
  function stop() {
    clearTimeout(timer.current);
    const ws = socket.current;
    if (ws?.readyState === WebSocket.OPEN) {
      stopping.current = true;
      if (ready.current && !inFlight.current) ws.send(JSON.stringify({ type: "stop" }));
      report("Saving session…");
      timer.current = setTimeout(() => { cleanup(); onFinish(); }, 130000);
    } else { cleanup(); onFinish(); }
  }
  async function start() {
    if (source === "video" && !file) { report("Choose a video first."); return; }
    run(true); predict(undefined); report("Opening source…");
    try {
      const el = video.current!;
      if (source === "webcam") {
        stream.current = await navigator.mediaDevices.getUserMedia({ video: { width: 1280, height: 720 }, audio: false });
        el.srcObject = stream.current;
      } else { url.current = URL.createObjectURL(file!); el.src = url.current; }
      await el.play();
      if (source === "video") el.pause();
      const ws = new WebSocket(socketUrl()); socket.current = ws;
      report("Connecting to model…");
      function frame() {
        if (ws.readyState !== WebSocket.OPEN || !el.videoWidth || el.ended) return;
        const c = canvas.current!;
        const scale = Math.min(1, 960 / el.videoWidth, 1080 / el.videoHeight);
        c.width = Math.round(el.videoWidth * scale); c.height = Math.round(el.videoHeight * scale);
        c.getContext("2d")!.drawImage(el, 0, 0, c.width, c.height);
        inFlight.current = true;
        captured.current = c.toDataURL("image/jpeg", .78);
        ws.send(JSON.stringify({ type: "frame", image: captured.current.split(",")[1] }));
      }
      ws.onopen = () => ws.send(JSON.stringify({ type: "start", token, name, source }));
      ws.onmessage = e => {
        const m = JSON.parse(e.data);
        if (m.type === "ready") {
          ready.current = true;
          if (stopping.current) ws.send(JSON.stringify({ type: "stop" }));
          else { report("Model loading and processing…"); frame(); }
        }
        if (m.type === "prediction") {
          inFlight.current = false;
          if (source === "video" && el.paused && !stopping.current) void el.play().catch(() => {});
          showFrame(captured.current);
          predict(m); onStats(m.stats); report("Monitoring · " + m.fps.toFixed(1) + " processing FPS");
          if (stopping.current) ws.send(JSON.stringify({ type: "stop" }));
          else timer.current = setTimeout(frame, 100);
        }
        if (m.type === "done") { cleanup(); report("Session saved."); onFinish(); }
        if (m.type === "error") { cleanup(); report(m.message); onFinish(); }
      };
      ws.onclose = () => { cleanup(); report("Connection closed. Check session history."); onFinish(); };
      ws.onerror = () => report("WebSocket connection failed. Check deployment settings.");
    } catch (e) { cleanup(); report((e as Error).message || "Could not open source."); }
  }
  const p = prediction;
  return <div className="monitor-grid">
    <section className="panel">
      <div className="source-controls">
        <label>Session name<input value={name} maxLength={100} disabled={running} onChange={e => rename(e.target.value)} /></label>
        <label>Video source<select value={source} disabled={running} onChange={e => choose(e.target.value as "video" | "webcam")}>
          <option value="video">Upload video</option><option value="webcam">Webcam</option>
        </select></label>
        {source === "video" && <label>Choose video<input type="file" accept="video/*" disabled={running} onChange={e => select(e.target.files?.[0])} /></label>}
      </div>
      <div className="video-stage" style={{ aspectRatio: ratio }}>
        <video ref={video} muted playsInline onEnded={stop}
          onLoadedMetadata={e => { if (e.currentTarget.videoWidth) setRatio(e.currentTarget.videoWidth + " / " + e.currentTarget.videoHeight); }} />
        {displayFrame && running && <img className="processed-frame" src={displayFrame} alt="Processed classroom frame" />}
        {p && running && <svg viewBox={`0 0 ${p.width} ${p.height}`} preserveAspectRatio="none" className="overlay">
          {p.people.map(person => {
            const [x,y,r,b] = person.box;
            return <g key={person.id} stroke="#65f1cf" strokeWidth="2" fill="none">
              <rect x={x} y={y} width={r-x} height={b-y} />
              {edges.map(([a,b]) => person.points[a] && person.points[b] &&
                <line key={a+b} x1={person.points[a][0]} y1={person.points[a][1]} x2={person.points[b][0]} y2={person.points[b][1]} />)}
              {Object.entries(person.points).map(([key, [cx,cy]]) => <circle key={key} cx={cx} cy={cy} r="3" fill="#65f1cf" />)}
              <text x={x+3} y={Math.max(15,y-5)} fill="#65f1cf" stroke="none" fontSize="15">
                {person.label ? title(person.label) : "Unclassified"} · {person.occlusion}
              </text>
            </g>;
          })}
        </svg>}
        {!running && <div className="video-placeholder">Select a source and start monitoring</div>}
        <canvas ref={canvas} hidden />
      </div>
      <div className="actions"><button className="primary" disabled={running} onClick={start}>Start monitoring</button>
        <button disabled={!running} onClick={stop}>Stop and save</button></div>
      <p role="status">{message}</p>
      <small>Video stays in the browser. Sampled frames are sent to the model server for processing.</small>
    </section>
    <section className="panel"><h2>Current detections</h2>
      {p && running ? p.people.length ? p.people.map(person => <div className="detection" key={person.id}>
        <strong>Track {person.id}</strong><span>{person.label ? title(person.label) : "Unclassified"}</span>
        <small>{person.occlusion} · {person.confidence === null ? "No score" : Math.round(person.confidence*100) + "% confidence"}</small>
      </div>) : <p>No people detected.</p> : <p>Detections appear during monitoring.</p>}
      <small>Track IDs are temporary and do not identify students.</small>
    </section>
  </div>;
}
