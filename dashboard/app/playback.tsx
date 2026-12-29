import { useEffect, useRef, useState } from "react";
import { Play, Pause, Maximize, RotateCcw } from "lucide-react";
import type { Api } from "./transfer";
import "./playback.css";

type Box = [number, string, number, number, number, number, number];
export type Analysis = {
  frames: number;
  samples: number;
  counts: Record<string, number>;
  timeline?: [number, Box[]][];
  width: number;
  height: number;
  step: number;
};
const colors: Record<string, string> = {
  attentive: "#61eed0",
  distracted: "#ffae89",
  writing: "#a8caff",
  hand_raising: "#ffdc68",
};
const display = (s: string) => s.replaceAll("_", " ");
function clock(t: number) {
  return Math.floor(t / 60) + ":" + String(Math.floor(t % 60)).padStart(2, "0");
}
function indexAt(points: NonNullable<Analysis["timeline"]>, ms: number) {
  let lo = 0,
    hi = points.length;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (points[mid][0] <= ms) lo = mid + 1;
    else hi = mid;
  }
  return lo - 1;
}
export function Playback({
  api,
  id,
  result,
}: {
  api: Api;
  id: string;
  result: Analysis;
}) {
  const movie = useRef<HTMLVideoElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  const [url, source] = useState(""),
    [failed, fail] = useState(false),
    [reload, renew] = useState(0);
  const [time, setTime] = useState(0),
    [duration, length] = useState(0),
    [playing, play] = useState(false),
    [boxes, toggle] = useState(true);
  const points = result.timeline ?? [];
  const index = indexAt(points, Math.round(time * 1000));
  const rows = points[index]?.[1] ?? [];
  const labels = Object.keys(result.counts);
  useEffect(() => {
    let active = true;
    fail(false);
    api<{ url: string }>("videos/" + id + "/playback")
      .then((r) => {
        if (active) source(r.url);
      })
      .catch(() => {
        if (active) fail(true);
      });
    return () => {
      active = false;
    };
  }, [api, id, reload]);
  useEffect(() => {
    if (!playing) return;
    const element = movie.current!;
    let frame = 0;
    function update() {
      setTime(element.currentTime);
      frame = requestAnimationFrame(update);
    }
    update();
    return () => cancelAnimationFrame(frame);
  }, [playing]);
  function pauseOrPlay() {
    const video = movie.current!;
    if (video.paused) void video.play().catch(() => fail(true));
    else video.pause();
  }
  return (
    <div className="review" ref={panel}>
      <div className="stats">
        <span>
          <strong>{rows.length}</strong> Classified now
        </span>
        {labels.map((label) => (
          <span key={label}>
            <i style={{ background: colors[label] }} />
            {display(label)}{" "}
            <strong>{rows.filter((row) => row[1] === label).length}</strong>
          </span>
        ))}
      </div>
      {failed && (
        <div className="p-4" role="alert">
          Playback unavailable. Check local storage and browser MP4 codec
          support.{" "}
          <button onClick={() => renew((n) => n + 1)}>Reload video</button>
        </div>
      )}
      <div className="screen">
        <video
          ref={movie}
          src={url || undefined}
          playsInline
          preload="metadata"
          aria-label="Analyzed recording"
          onClick={pauseOrPlay}
          onLoadedMetadata={(e) => length(e.currentTarget.duration)}
          onPlay={() => play(true)}
          onPause={() => play(false)}
          onSeeked={(e) => setTime(e.currentTarget.currentTime)}
          onError={() => fail(true)}
        />
        {boxes &&
          rows.map(([slot, label, confidence, x1, y1, x2, y2]) => {
            const color = colors[label] || "white";
            return (
              <div
                className="bounds"
                key={slot}
                style={{
                  borderColor: color,
                  left: (x1 / result.width) * 100 + "%",
                  top: (y1 / result.height) * 100 + "%",
                  width: ((x2 - x1) / result.width) * 100 + "%",
                  height: ((y2 - y1) / result.height) * 100 + "%",
                }}
              >
                <span
                  style={{
                    background: color,
                    top: y1 / result.height < 0.1 ? 0 : undefined,
                    right: x1 / result.width > 0.55 ? 0 : undefined,
                  }}
                >
                  {display(label)} {Math.round(confidence * 100)}%
                </span>
              </div>
            );
          })}
      </div>
      <div className="controls">
        <button aria-label={playing ? "Pause" : "Play"} onClick={pauseOrPlay}>
          {playing ? <Pause /> : <Play />}
        </button>
        <button
          aria-label="Restart video"
          onClick={() => (movie.current!.currentTime = 0)}
        >
          <RotateCcw />
        </button>
        <input
          type="range"
          aria-label="Video position"
          max={duration || 0}
          step="0.01"
          value={time}
          onChange={(e) => {
            movie.current!.currentTime = +e.target.value;
            setTime(+e.target.value);
          }}
        />
        <span>
          {clock(time)} / {clock(duration)}
        </span>
        <button aria-pressed={boxes} onClick={() => toggle(!boxes)}>
          {boxes ? "Hide boxes" : "Show boxes"}
        </button>
        <button
          aria-label="Full screen"
          onClick={() =>
            document.fullscreenElement
              ? document.exitFullscreen()
              : panel.current?.requestFullscreen()
          }
        >
          <Maximize />
        </button>
      </div>
      <div className="current">
        <strong>Current detections</strong>
        {rows.length === 0 ? (
          <p>No classified poses at this point.</p>
        ) : (
          rows.map(([slot, label, confidence]) => (
            <p key={slot}>
              Track {slot} · {display(label)} · {Math.round(confidence * 100)}%
              confidence
            </p>
          ))
        )}
        {result.step > 1 && (
          <small>
            Overlay sampled every {result.step} inference steps. Totals include
            all samples.
          </small>
        )}
      </div>
    </div>
  );
}
