import { useState } from "react";
import type { Api } from "./transfer";
export type Device = {
  id: string;
  name: string;
  type: string;
  location: string;
  firmware: string;
  createdAt: string;
  lastActivity?: string;
  archived: boolean;
};
export const date = (value: string) => new Date(value).toLocaleString();
export const size = (bytes: number) =>
  bytes >= 2 ** 30
    ? (bytes / 2 ** 30).toFixed(2) + " GiB"
    : bytes >= 2 ** 20
      ? (bytes / 2 ** 20).toFixed(1) + " MiB"
      : bytes.toLocaleString() + " B";
export type Action = (work: () => Promise<void>) => void;
export function Inventory({
  devices,
  api,
  admin,
  run,
  view,
}: {
  devices: Device[];
  api: Api;
  admin: boolean;
  run: Action;
  view: (id: string) => void;
}) {
  const [edit, set] = useState<Device | null>(null);
  return (
    <div className="grid gap-5">
      <section>
        <h2>Recording inventory</h2>
        <p>
          Activity reflects verified uploads in the last 24 hours. Devices do
          not report live connectivity.
        </p>
      </section>
      {admin && (
        <form
          key={edit?.id || "new"}
          className="!w-full md:grid-cols-2"
          onSubmit={(e) => {
            e.preventDefault();
            const form = e.currentTarget;
            const data = Object.fromEntries(new FormData(form));
            run(async () => {
              await api(
                "devices" + (edit ? "/" + edit.id : ""),
                edit ? "PATCH" : "POST",
                data,
              );
              form.reset();
              set(null);
            });
          }}
        >
          <label>
            Device name
            <input
              required
              maxLength={100}
              name="name"
              defaultValue={edit?.name}
            />
          </label>
          <label>
            Device type
            <select
              className="block mt-1 w-full"
              name="type"
              defaultValue={edit?.type}
            >
              {["Webcam", "Mobile camera", "External camera", "Other"].map(
                (t) => (
                  <option key={t}>{t}</option>
                ),
              )}
            </select>
          </label>
          <label>
            Location
            <input
              name="location"
              maxLength={120}
              defaultValue={edit?.location}
            />
          </label>
          <label>
            Firmware version
            <input
              name="firmware"
              maxLength={64}
              defaultValue={edit?.firmware}
            />
          </label>
          <button className="primary">
            {edit ? "Save changes" : "Register device"}
          </button>
          {edit && (
            <button type="button" onClick={() => set(null)}>
              Cancel
            </button>
          )}
        </form>
      )}
      {devices.length === 0 && <section>No devices registered yet.</section>}
      {devices.map((d) => (
        <section key={d.id}>
          <h2>
            {d.name} ·{" "}
            {d.archived
              ? "Archived"
              : !d.lastActivity
                ? "No activity"
                : Date.now() - Date.parse(d.lastActivity) < 86400000
                  ? "Recently active"
                  : "Inactive"}
          </h2>
          <p>
            {d.type} · {d.location || "Location unknown"} · Firmware{" "}
            {d.firmware || "unknown"}
          </p>
          <p>
            Registered {date(d.createdAt)} · Last upload{" "}
            {d.lastActivity ? date(d.lastActivity) : "—"}
          </p>
          <small>ID {d.id}</small>
          <div className="flex flex-wrap gap-2 mt-3">
            <button onClick={() => view(d.id)}>View videos</button>
            {admin && !d.archived && (
              <>
                <button
                  onClick={() => {
                    set(d);
                    window.scrollTo(0, 0);
                  }}
                >
                  Edit
                </button>
                <button
                  onClick={() =>
                    confirm(
                      "Archive " + d.name + "? Linked videos will remain.",
                    ) &&
                    run(async () => {
                      await api("devices/" + d.id, "DELETE");
                      set(null);
                    })
                  }
                >
                  Archive
                </button>
              </>
            )}
          </div>
        </section>
      ))}
    </div>
  );
}
