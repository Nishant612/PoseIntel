"use client";
import { useEffect, useState } from "react";
import {
  BarChart,
  Bar,
  ResponsiveContainer,
  XAxis,
  YAxis,
  Tooltip,
  CartesianGrid,
} from "recharts";
import {
  Activity,
  LayoutDashboard,
  Building,
  Camera,
  MonitorPlay,
  List,
  ChartColumn,
  Server,
  Bell,
  History,
  Settings,
} from "lucide-react";

const pages = {
  Overview: LayoutDashboard,
  Organization: Building,
  Cameras: Camera,
  Previews: MonitorPlay,
  Events: List,
  Analytics: ChartColumn,
  Workers: Server,
  Alerts: Bell,
  Sessions: History,
  Settings,
};
const columns = {
  Cameras: ["name", "kind", "source", "id"],
  Events: ["label", "confidence", "trackId", "sessionId", "createdAt"],
  Workers: ["name", "capacity", "id"],
  Alerts: ["message", "eventId", "createdAt"],
  Sessions: ["cameraId", "workerId", "createdAt", "endedAt", "id"],
};
type Resource = keyof typeof columns;
type Row = { id: string; createdAt: string; [key: string]: string | number };
type Data = Record<Resource, Row[]> & {
  org: { name: string; id: string; createdAt: string };
};
const lists = Object.keys(columns) as Resource[];
const date = (s: string | number) => new Date(s).toLocaleString();
function Clip() {
  const [url, set] = useState("");
  useEffect(
    () => () => {
      if (url) URL.revokeObjectURL(url);
    },
    [url],
  );
  return (
    <section>
      <h2>Local video</h2>
      <small>
        Select a clip for visual review. Playback stays in this browser and is
        independent of event times.
      </small>
      <input
        aria-label="Local video"
        type="file"
        accept="video/*"
        onChange={(e) => {
          const file = e.target.files?.[0];
          set(file ? URL.createObjectURL(file) : "");
        }}
      />
      {url && <video className="mt-4" controls src={url} />}
    </section>
  );
}
function Records({
  kind,
  rows,
  data,
}: {
  kind: Resource;
  rows: Row[];
  data: Data;
}) {
  function render(key: string, v: string | number) {
    if (key === "confidence") return (Number(v) * 100).toFixed(1) + "%";
    if (key.endsWith("At")) return v ? date(v) : "Open";
    if (key.endsWith("Id") || key === "id") {
      const name = (
        key === "cameraId"
          ? data.Cameras
          : key === "workerId"
            ? data.Workers
            : []
      ).find((x) => x.id === v)?.name;
      return <span title={String(v)}>{name || String(v).slice(0, 8)}</span>;
    }
    return v;
  }
  return rows.length ? (
    <div className="overflow-auto">
      <table>
        <thead>
          <tr>
            {columns[kind].map((k) => (
              <th key={k}>{k.replace(/([A-Z])/g, " $1")}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.id}>
              {columns[kind].map((k) => (
                <td key={k}>{render(k, r[k])}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  ) : (
    <p>No {kind.toLowerCase()} in this selection.</p>
  );
}
export default function Home() {
  const [token, auth] = useState(""),
    [message, msg] = useState(""),
    [busy, wait] = useState(false);
  if (token)
    return (
      <Dashboard
        token={token}
        logout={(expired = false) => {
          auth("");
          msg(expired ? "Session expired. Sign in again." : "");
        }}
      />
    );
  return (
    <main className="min-h-screen grid place-items-center p-5 bg-[#112340]">
      <form
        onSubmit={async (e) => {
          e.preventDefault();
          wait(true);
          msg("");
          const body = Object.fromEntries(new FormData(e.currentTarget));
          try {
            const res = await fetch("/api/auth/login", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify(body),
              signal: AbortSignal.timeout(10000),
            });
            if (!res.ok)
              return msg(
                res.status === 401
                  ? "Check your email and password."
                  : "Sign-in failed. Try again.",
              );
            const t = (await res.json()).accessToken;
            if (!t) throw Error();
            auth(t);
          } catch {
            msg("Cannot reach the sign-in service.");
          } finally {
            wait(false);
          }
        }}
      >
        <Activity color="#255ace" size={36} />
        <h1>PoseIntel</h1>
        <p>Sign in to your organization</p>
        <label>
          Email
          <input required type="email" name="email" autoComplete="username" />
        </label>
        <label>
          Password
          <input
            required
            type="password"
            name="password"
            autoComplete="current-password"
          />
        </label>
        {message && <p role="alert">{message}</p>}
        <button className="primary" disabled={busy}>
          Sign in
        </button>
      </form>
    </main>
  );
}
function Dashboard({
  token,
  logout,
}: {
  token: string;
  logout: (expired?: boolean) => void;
}) {
  const [view, go] = useState("Overview"),
    [data, save] = useState<Data>(),
    [error, fail] = useState(false),
    [tick, retry] = useState(0),
    [seconds, interval] = useState(15),
    [camera, pick] = useState(""),
    [stamp, time] = useState(""),
    [filter, search] = useState(""),
    [page, turn] = useState(1);
  const kind = lists.find((k) => k === view);
  useEffect(() => {
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    async function read(path: string) {
      const r = await fetch("/api/" + path, {
        headers: { Authorization: "Bearer " + token },
        cache: "no-store",
        signal: AbortSignal.any([controller.signal, AbortSignal.timeout(9000)]),
      });
      if (r.status === 401 && !controller.signal.aborted) logout(true);
      if (!r.ok) throw Error();
      return r.json();
    }
    async function refresh() {
      try {
        const [org, ...rows] = await Promise.all([
          read("organization"),
          ...lists.map((k) =>
            read(
              k.toLowerCase() + "?limit=100&page=" + (k === kind ? page : 1),
            ),
          ),
        ]);
        if (controller.signal.aborted) return;
        if (!org.name || !rows.every(Array.isArray)) throw Error();
        save({
          org,
          ...Object.fromEntries(lists.map((k, i) => [k, rows[i]])),
        } as Data);
        time(new Date().toLocaleTimeString());
        fail(false);
      } catch {
        if (!controller.signal.aborted) fail(true);
      }
      if (!controller.signal.aborted)
        timer = setTimeout(refresh, seconds * 1000);
    }
    refresh();
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [token, seconds, tick, kind, page, logout]);
  const cam = data?.Cameras.find((c) => c.id === camera) || data?.Cameras[0];
  const sessions = new Set(
    data?.Sessions.filter((s) => s.cameraId === cam?.id).map((s) => s.id),
  );
  const counts = new Map<string, number>();
  data?.Events.forEach((e) =>
    counts.set(String(e.label), (counts.get(String(e.label)) || 0) + 1),
  );
  const chart = Array.from(counts, ([label, count]) => ({ label, count }));
  return (
    <div className="lg:flex min-h-screen">
      <nav className="lg:w-60 shrink-0">
        <strong className="flex gap-3 text-white text-xl mb-5">
          <Activity color="#65e3ca" />
          PoseIntel
        </strong>
        <div className="flex lg:flex-col gap-1 overflow-auto">
          {Object.entries(pages).map(([name, Icon]) => (
            <button
              key={name}
              aria-current={name === view}
              onClick={() => {
                if (page !== 1) save(undefined);
                go(name);
                turn(1);
                search("");
              }}
            >
              <Icon size={18} />
              {name}
            </button>
          ))}
        </div>
      </nav>
      <main className="min-w-0 flex-1 grid content-start gap-5 p-4 md:p-9">
        <header className="flex flex-wrap justify-between gap-3 items-center">
          <div className="break-all">
            <small>{data?.org.name}</small>
            <h1>{view}</h1>
          </div>
          <div className="flex items-center gap-3 flex-wrap">
            <small aria-live="polite">{stamp ? "Updated " + stamp : ""}</small>
            <button onClick={() => retry(tick + 1)}>Refresh</button>
            <button onClick={() => logout()}>Sign out</button>
          </div>
        </header>
        {error ? (
          <section role="alert">
            Connection lost.{" "}
            {data ? "Showing the last successful update. " : ""}Retrying
            automatically.{" "}
            <button onClick={() => retry(tick + 1)}>Retry now</button>
          </section>
        ) : (
          !data && <p>Loading records…</p>
        )}
        {data && (
          <>
            {view === "Overview" && (
              <div className="grid grid-cols-2 xl:grid-cols-4 gap-4">
                {(["Cameras", "Workers", "Sessions", "Alerts"] as const).map(
                  (k) => {
                    const Icon = pages[k];
                    return (
                      <section key={k}>
                        <Icon color="#255ace" />
                        <div className="text-3xl font-bold mt-4">
                          {data[k].length}
                          {data[k].length === 100 ? " +" : ""}
                        </div>
                        {k}
                      </section>
                    );
                  },
                )}
              </div>
            )}
            {(view === "Overview" || view === "Analytics") && (
              <section>
                <h2>Observations by label</h2>
                <small>
                  Latest {data.Events.length} events · Up to 100 records per
                  category
                </small>
                {chart.length ? (
                  <div style={{ height: Math.max(210, chart.length * 44) }}>
                    <ResponsiveContainer>
                      <BarChart
                        data={chart}
                        layout="vertical"
                        margin={{ right: 20 }}
                      >
                        <CartesianGrid horizontal={false} stroke="#e6edf6" />
                        <XAxis type="number" allowDecimals={false} />
                        <YAxis
                          type="category"
                          dataKey="label"
                          width={100}
                          fontSize={12}
                        />
                        <Tooltip />
                        <Bar
                          dataKey="count"
                          fill="#3169dd"
                          maxBarSize={26}
                          radius={[0, 6, 6, 0]}
                        />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                ) : (
                  <p>No observations yet.</p>
                )}
              </section>
            )}
            {view === "Overview" && (
              <section>
                <h2>Recent events</h2>
                <Records
                  kind="Events"
                  rows={data.Events.slice(0, 5)}
                  data={data}
                />
              </section>
            )}
            {kind && (
              <section>
                <input
                  className="mb-4"
                  placeholder="Filter this page"
                  aria-label="Filter this page"
                  value={filter}
                  onChange={(e) => search(e.target.value)}
                />
                <Records
                  kind={kind}
                  data={data}
                  rows={data[kind].filter((r) =>
                    columns[kind].some((k) =>
                      String(r[k]).toLowerCase().includes(filter.toLowerCase()),
                    ),
                  )}
                />
                <div className="flex gap-3 mt-5 items-center">
                  {[-1, 1].map((n) => (
                    <button
                      key={n}
                      disabled={
                        n < 0
                          ? page === 1
                          : data[kind].length < 100 || page >= 10000
                      }
                      onClick={() => {
                        save(undefined);
                        search("");
                        turn(page + n);
                      }}
                    >
                      {n < 0 ? "Previous" : "Next"}
                    </button>
                  ))}{" "}
                  Page {page}
                </div>
              </section>
            )}
            {view === "Previews" && (
              <>
                <section>
                  <h2>Camera observations</h2>
                  {cam ? (
                    <>
                      <select
                        aria-label="Camera"
                        value={cam.id}
                        onChange={(e) => pick(e.target.value)}
                      >
                        {data.Cameras.map((c) => (
                          <option key={c.id} value={c.id}>
                            {c.name}
                          </option>
                        ))}
                      </select>
                      <p className="my-4">
                        Matched across the latest 100 cameras, sessions and
                        events.
                      </p>
                      <Records
                        kind="Events"
                        data={data}
                        rows={data.Events.filter((e) =>
                          sessions.has(String(e.sessionId)),
                        )}
                      />
                    </>
                  ) : (
                    <p>No cameras registered.</p>
                  )}
                </section>
                <Clip />
              </>
            )}
            {view === "Organization" && (
              <section>
                <h2>{data.org.name}</h2>
                <p>{data.org.id}</p>Created {date(data.org.createdAt)}
              </section>
            )}
            {view === "Settings" && (
              <section>
                <label>
                  Refresh interval for this session{" "}
                  <select
                    value={seconds}
                    onChange={(e) => interval(Number(e.target.value))}
                  >
                    {[5, 15, 30, 60].map((n) => (
                      <option key={n} value={n}>
                        {n} seconds
                      </option>
                    ))}
                  </select>
                </label>
              </section>
            )}
          </>
        )}
      </main>
    </div>
  );
}
