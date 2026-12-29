import { useEffect, useMemo, useRef, useState } from "react";
import {
  Activity,
  LayoutDashboard,
  Upload,
  Film,
  Camera,
  ChartColumn,
} from "lucide-react";
import { Inventory, Device, size, Action } from "./inventory";
import { Summary, Metrics } from "./summary";
import { client, transfer } from "./transfer";
import "./operations.css";

import { Video, blank, Detail, Recordings } from "./recordings";
const sections = {
  Dashboard: LayoutDashboard,
  "Upload video": Upload,
  "Video library": Film,
  Devices: Camera,
};
export function Operations({
  token,
  exit,
  legacy,
}: {
  token: string;
  exit: () => void;
  legacy: () => void;
}) {
  const api = useMemo(() => client(token, exit), [token, exit]);
  const [page, go] = useState("Dashboard"),
    [query, filter] = useState(blank),
    [tick, update] = useState(0);
  const [metrics, setMetrics] = useState<Metrics>(),
    [devices, setDevices] = useState<Device[]>([]),
    [list, setList] = useState<{ items: Video[]; total: number }>();
  const [selected, select] = useState(""),
    [detail, inspect] = useState<Video>();
  const [error, report] = useState(""),
    [busy, wait] = useState(false),
    [loading, load] = useState(true);
  const [file, pick] = useState<File>(),
    [device, link] = useState(""),
    [resume, target] = useState<Video>(),
    [message, show] = useState("");
  const retryId = useRef<string | undefined>(undefined);
  const control = useRef<AbortController | null>(null);
  const refresh = () => update((n) => n + 1);
  const active = metrics?.active || !!control.current;
  useEffect(() => {
    const visible = () => {
      if (!document.hidden) refresh();
    };
    document.addEventListener("visibilitychange", visible);
    const timer = active ? setInterval(visible, 5000) : undefined;
    return () => {
      clearInterval(timer);
      document.removeEventListener("visibilitychange", visible);
    };
  }, [active]);
  useEffect(() => () => control.current?.abort(), []);
  useEffect(() => {
    let valid = true;
    const params = new URLSearchParams(
      Object.entries(query).filter(([, v]) => v),
    );
    Promise.all([
      api<Metrics>("dashboard"),
      api<Device[]>("devices"),
      api<typeof list>("videos?" + params),
      selected ? api<Video>("videos/" + selected) : undefined,
    ])
      .then(([m, d, l, v]) => {
        if (valid) {
          setMetrics(m);
          setDevices(d);
          setList(l);
          inspect(v);
        }
      })
      .catch((e) => {
        if (valid) report(e.message);
      })
      .finally(() => {
        if (valid) load(false);
      });
    return () => {
      valid = false;
    };
  }, [api, query, tick, selected]);
  const run: Action = async (work) => {
    if (busy) return;
    wait(true);
    report("");
    try {
      await work();
    } catch (e) {
      report((e as Error).message);
    } finally {
      wait(false);
      refresh();
    }
  };
  function navigate(name: string, video?: Video) {
    retryId.current = video?.id;
    go(name);
    target(video);
    pick(undefined);
    link("");
    show("");
    report("");
    select("");
    inspect(undefined);
    filter(blank);
  }
  function change(patch: Partial<typeof blank>) {
    filter({ ...query, page: "1", ...patch });
    load(true);
  }
  function actions(v: Video) {
    const ready = v.status === "READY",
      failed = ["INTEGRITY_FAILED", "FAILED"].includes(v.status);
    return (
      <div className="flex flex-wrap gap-2">
        {!selected && (
          <button
            onClick={() => {
              select(v.id);
              load(true);
            }}
          >
            {v.job === "DONE" ? "View results" : "Details"}
          </button>
        )}
        {metrics?.admin && (
          <>
            {(failed || ["UPLOADING", "PAUSED"].includes(v.status)) && (
              <button onClick={() => navigate("Upload video", v)}>
                {failed ? "Retry upload" : "Resume"}
              </button>
            )}
            {ready && v.job === "DONE" && v.results && !v.results.timeline && (
              <button
                className="primary"
                onClick={() =>
                  run(async () => {
                    await api("videos/" + v.id + "/playback-analysis", "POST");
                  })
                }
              >
                Generate playback overlays
              </button>
            )}
            {ready && ["IDLE", "FAILED"].includes(v.job) && (
              <button
                className="primary"
                onClick={() =>
                  run(async () => {
                    await api("videos/" + v.id + "/analyze", "POST");
                  })
                }
              >
                {v.job === "FAILED" ? "Retry analysis" : "Analyze video"}
              </button>
            )}
            {v.job !== "PROCESSING" &&
              !["VERIFYING", "COMPLETING", "STARTING"].includes(v.status) && (
                <button
                  className="danger"
                  onClick={() =>
                    confirm(
                      "Permanently delete " + v.filename + " and its results?",
                    ) &&
                    run(async () => {
                      await api("videos/" + v.id, "DELETE");
                      select("");
                      inspect(undefined);
                      change({});
                    })
                  }
                >
                  Delete
                </button>
              )}
          </>
        )}
      </div>
    );
  }
  const uploading = page === "Upload video";
  return (
    <div className="operations">
      <nav>
        <div className="flex gap-2 items-center text-xl font-semibold text-white mb-5">
          <Activity />
          PoseIntel
        </div>
        {Object.entries(sections).map(
          ([name, Icon]) =>
            (metrics?.admin || name !== "Upload video") && (
              <button
                disabled={busy}
                key={name}
                aria-current={page === name}
                onClick={() => navigate(name)}
              >
                <Icon size={18} />
                {name}
              </button>
            ),
        )}
        <button disabled={busy} onClick={legacy}>
          <ChartColumn size={18} />
          Existing analysis
        </button>
        <button onClick={exit}>Sign out</button>
      </nav>
      <main className="grid content-start gap-5 min-w-0 p-4 lg:p-8">
        <header className="flex flex-wrap justify-between gap-3 items-center">
          <h1>{selected ? "Video details" : page}</h1>
          <div className="flex gap-2">
            {selected && (
              <button
                onClick={() => {
                  select("");
                  inspect(undefined);
                }}
              >
                Back
              </button>
            )}
            <button
              onClick={() => {
                report("");
                refresh();
              }}
            >
              Refresh
            </button>
            {metrics?.admin && !uploading && (
              <button
                className="primary"
                onClick={() => navigate("Upload video")}
              >
                New upload
              </button>
            )}
          </div>
        </header>
        {error && (
          <section role="alert" className="danger">
            {error}
          </section>
        )}
        {loading && <p role="status">Loading recordsâ€¦</p>}
        {metrics && list && (
          <>
            {selected ? (
              detail && <Detail api={api} detail={detail} actions={actions} />
            ) : page === "Devices" ? (
              <Inventory
                devices={devices}
                admin={metrics.admin}
                api={api}
                run={run}
                view={(deviceId) => {
                  navigate("Video library");
                  filter({ ...blank, deviceId });
                }}
              />
            ) : uploading ? (
              <section className="grid gap-4">
                <h2>
                  {resume
                    ? "Reselect " + resume.filename
                    : "Select a recording"}
                </h2>
                <label
                  className="drop"
                  onDragOver={(e) => e.preventDefault()}
                  onDrop={(e) => {
                    e.preventDefault();
                    if (!busy) {
                      retryId.current = resume?.id;
                      pick(e.dataTransfer.files[0]);
                    }
                  }}
                >
                  <Upload className="mx-auto mb-3" size={32} />
                  Drop an MP4 or choose a file Â· up to{" "}
                  {size(metrics.limits.maxBytes)}
                  <input
                    aria-label="Video file"
                    type="file"
                    disabled={busy}
                    accept=".mp4,video/mp4"
                    onChange={(e) => {
                      retryId.current = resume?.id;
                      pick(e.target.files?.[0]);
                    }}
                  />
                </label>
                {file && (
                  <p>
                    {file.name} Â· {size(file.size)}
                  </p>
                )}
                {!resume && (
                  <label>
                    Recording device{" "}
                    <select
                      value={device}
                      disabled={busy}
                      onChange={(e) => link(e.target.value)}
                    >
                      <option value="">Unassigned</option>
                      {devices
                        .filter((d) => !d.archived)
                        .map((d) => (
                          <option key={d.id} value={d.id}>
                            {d.name}
                          </option>
                        ))}
                    </select>
                  </label>
                )}
                <small>
                  Closing this tab stops the transfer. Resume from the library
                  with the same file. Delete the record to discard parts.
                </small>
                <p role="status">{message}</p>
                {busy ? (
                  <button onClick={() => control.current?.abort()}>
                    Cancel upload
                  </button>
                ) : (
                  <button
                    disabled={!file}
                    className="primary"
                    onClick={() =>
                      run(async () => {
                        control.current = new AbortController();
                        try {
                          await transfer(
                            api,
                            file!,
                            device,
                            metrics.limits.maxBytes,
                            control.current,
                            show,
                            retryId.current,
                            (id) => {
                              retryId.current = id;
                            },
                          );
                          navigate("Video library");
                        } catch (e) {
                          show(
                            "Transfer stopped. Check the library before retrying.",
                          );
                          throw e;
                        } finally {
                          control.current = null;
                        }
                      })
                    }
                  >
                    {error
                      ? "Retry upload"
                      : resume
                        ? "Resume upload"
                        : "Start upload"}
                  </button>
                )}
                {error && (
                  <button onClick={() => navigate("Video library")}>
                    Open video library
                  </button>
                )}
              </section>
            ) : (
              <>
                {page === "Dashboard" && <Summary data={metrics} />}
                <Recordings
                  page={page}
                  list={list}
                  query={query}
                  change={change}
                  devices={devices}
                  actions={actions}
                />
              </>
            )}
          </>
        )}
      </main>
    </div>
  );
}
