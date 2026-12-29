"use client";
import { useState } from "react";

type Observation = { id: string; createdAt: string; label?: string | number };
type Props = {
  view: string;
  token: string;
  events: Observation[];
  refresh: () => void;
  expired: () => void;
};

export function AdminActions({ view, token, events, refresh, expired }: Props) {
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const camera = view === "Cameras";
  const alert = view === "Alerts";
  if (!camera && !alert && view !== "Organization") return null;
  const action = camera
    ? "Register camera"
    : alert
      ? "Create alert"
      : "Rename organization";
  return (
    <details className="bg-white rounded-xl border border-slate-200 p-4 min-w-0">
      <summary className="cursor-pointer font-semibold">
        {action} · Admin
      </summary>
      <form
        className="mt-3 flex flex-wrap items-end gap-3"
        onSubmit={async (e) => {
          e.preventDefault();
          if (busy) return;
          const form = e.currentTarget;
          const body = Object.fromEntries(new FormData(form));
          setBusy(true);
          setNotice("");
          try {
            const result = await fetch("/api/" + view.toLowerCase(), {
              method: view === "Organization" ? "PATCH" : "POST",
              headers: {
                Authorization: "Bearer " + token,
                "Content-Type": "application/json",
              },
              body: JSON.stringify(body),
              signal: AbortSignal.timeout(10000),
            });
            if (result.status === 401) return expired();
            if (result.status === 403)
              return setNotice("Administrator access required.");
            if (!result.ok)
              return setNotice(
                "Could not save. Check the fields and try again.",
              );
            form.reset();
            setNotice(
              camera
                ? "Camera registered. Scheduling requires an operator assignment."
                : "Saved.",
            );
            refresh();
          } catch {
            setNotice("Save could not be confirmed. Refresh before retrying.");
          } finally {
            setBusy(false);
          }
        }}
      >
        {!alert && (
          <label>
            Name
            <input className="block" required maxLength={100} name="name" />
          </label>
        )}
        {camera && (
          <>
            <label>
              Kind
              <select className="block" name="kind">
                <option>FILE</option>
                <option>RTSP</option>
                <option>WEBCAM</option>
              </select>
            </label>
            <label>
              Source alias
              <input
                className="block"
                name="source"
                required
                maxLength={80}
                pattern="[A-Za-z0-9][A-Za-z0-9_.\-]*"
                placeholder="north"
              />
            </label>
          </>
        )}
        {alert && (
          <>
            <label className="min-w-0">
              Observation
              <select className="block" required name="eventId" defaultValue="">
                <option value="" disabled>
                  {events.length ? "Select an event" : "No events yet"}
                </option>
                {events.map((row) => (
                  <option key={row.id} value={row.id}>
                    {row.label} · {new Date(row.createdAt).toLocaleString()} ·{" "}
                    {row.id.slice(0, 8)}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Message
              <input
                className="block"
                name="message"
                required
                maxLength={500}
              />
            </label>
          </>
        )}
        <button
          className="primary"
          disabled={busy || (alert && !events.length)}
        >
          {action}
        </button>
        <p role="status" className="w-full">
          {notice}
        </p>
      </form>
    </details>
  );
}
