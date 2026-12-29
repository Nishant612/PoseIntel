import { Playback, type Analysis } from "./playback";
import type { Api } from "./transfer";
import { Device, date, size } from "./inventory";
import type { ReactNode } from "react";
export type Video = {
  id: string;
  filename: string;
  size: number;
  device?: Device;
  progress: number;
  status: string;
  job: string;
  createdAt: string;
  error?: string;
  sha256: string;
  history: { message: string; createdAt: string }[];
  results?: Analysis;
};
const integrity = (v: Video) =>
  ({ READY: "Verified", VERIFYING: "Checking", INTEGRITY_FAILED: "Failed" })[
    v.status
  ] || "Pending";
const human = (s: string) => s.toLowerCase().replaceAll("_", " ");
export const blank = { search: "", status: "", deviceId: "", page: "1" };

type Actions = (v: Video) => ReactNode;
export function Detail({
  detail,
  api,
  actions,
}: {
  detail: Video;
  api: Api;
  actions: Actions;
}) {
  return (
    <section>
      <h2>{detail.filename}</h2>
      <p>
        {size(detail.size)} Â· {detail.device?.name || "Unassigned"} Â·{" "}
        {date(detail.createdAt)}
      </p>
      <p>
        Upload {human(detail.status)} ({detail.progress}%) Â· Integrity{" "}
        {integrity(detail)} Â· Analysis {human(detail.job)}
      </p>
      <p className="my-3">
        <small>SHA-256 {detail.sha256}</small>
      </p>
      {detail.error && <p className="danger">{detail.error}</p>}
      {actions(detail)}
      {detail.results && (
        <div className="my-6">
          <h2>Analysis results</h2>
          {detail.job === "DONE" &&
            (detail.results.timeline ? (
              <Playback id={detail.id} result={detail.results} api={api} />
            ) : (
              <p>
                Older summary. Ask an administrator to generate playback
                overlays.
              </p>
            ))}
          <h2>Whole recording</h2>
          <p>
            {detail.results.frames} frames Â· {detail.results.samples} sampled
          </p>
          {Object.entries(detail.results.counts).map(([label, n]) => (
            <p key={label}>
              {human(label)} Â· {n}
            </p>
          ))}
          <small>
            Counts are detections across sampled frames. Legacy classifier
            labels cannot establish attention or identity.
          </small>
        </div>
      )}
      <h2 className="mt-6">Activity</h2>
      {detail.history.map((h, i) => (
        <p key={i}>
          <small>{date(h.createdAt)}</small> Â· {h.message}
        </p>
      ))}
    </section>
  );
}
export function Recordings({
  page,
  list,
  query,
  change,
  devices,
  actions,
}: {
  page: string;
  list: { items: Video[]; total: number };
  query: typeof blank;
  change: (p: Partial<typeof blank>) => void;
  devices: Device[];
  actions: Actions;
}) {
  return (
    <section>
      <h2>
        {page === "Dashboard" ? "Recent uploads" : "Recordings"} Â· {list.total}
      </h2>
      <div className="flex flex-wrap items-center gap-2 mb-4">
        {page === "Video library" && (
          <a
            href="/posture/index.html"
            target="_blank"
            rel="noopener noreferrer"
            className="text-sm font-medium underline"
          >
            Local posture preview
          </a>
        )}
        <input
          className="!w-auto !mt-0"
          type="search"
          placeholder="Search filename"
          aria-label="Search filename"
          value={query.search}
          onChange={(e) => change({ search: e.target.value })}
        />
        <select
          aria-label="Upload status"
          value={query.status}
          onChange={(e) => change({ status: e.target.value })}
        >
          <option value="">All statuses</option>
          {[
            "STARTING",
            "UPLOADING",
            "PAUSED",
            "FAILED",
            "COMPLETING",
            "VERIFYING",
            "INTEGRITY_FAILED",
            "READY",
            "DELETING",
          ].map((s) => (
            <option key={s} value={s}>
              {human(s)}
            </option>
          ))}
        </select>
        <select
          aria-label="Filter device"
          value={query.deviceId}
          onChange={(e) => change({ deviceId: e.target.value })}
        >
          <option value="">All devices</option>
          {devices.map((d) => (
            <option key={d.id} value={d.id}>
              {d.name}
            </option>
          ))}
        </select>
      </div>
      {!list.items.length ? (
        <p>No matching videos. Upload an MP4 or adjust filters.</p>
      ) : (
        <div className="overflow-x-auto">
          <table>
            <thead>
              <tr>
                {[
                  "Filename",
                  "Device",
                  "Upload",
                  "Integrity",
                  "Analysis",
                  "Uploaded",
                  "Actions",
                ].map((h) => (
                  <th key={h}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {list.items.map((v) => (
                <tr key={v.id}>
                  <td className="max-w-52 whitespace-normal">
                    <strong>{v.filename}</strong>
                    <br />
                    <small>{size(v.size)}</small>
                  </td>
                  <td>{v.device?.name || "â€”"}</td>
                  <td>
                    {human(v.status)} Â· {v.progress}%
                    <progress
                      aria-label={v.filename}
                      value={v.progress}
                      max={100}
                    />
                  </td>
                  <td>{integrity(v)}</td>
                  <td>{human(v.job)}</td>
                  <td>{new Date(v.createdAt).toLocaleDateString()}</td>
                  <td>{actions(v)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <div className="flex items-center justify-end gap-3 mt-4">
        <button
          disabled={+query.page <= 1}
          onClick={() => change({ page: String(+query.page - 1) })}
        >
          Previous
        </button>
        {query.page}
        <button
          disabled={+query.page * 10 >= list.total}
          onClick={() => change({ page: String(+query.page + 1) })}
        >
          Next
        </button>
      </div>
    </section>
  );
}
