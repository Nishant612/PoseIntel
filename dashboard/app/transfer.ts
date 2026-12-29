import { createSHA256 } from "hash-wasm";

export class Failure extends Error {
  constructor(
    message: string,
    public status: number,
  ) {
    super(message);
  }
}
export type Api = <T>(
  path: string,
  method?: string,
  body?: unknown,
  signal?: AbortSignal,
) => Promise<T>;
export function client(token: string, logout: () => void): Api {
  return async (path, method = "GET", body, signal) => {
    let res: Response;
    try {
      res = await fetch("/api/" + path, {
        method,
        headers: {
          Authorization: "Bearer " + token,
          "Content-Type": "application/json",
        },
        body: JSON.stringify(body),
        signal: AbortSignal.any([
          AbortSignal.timeout(45000),
          ...(signal ? [signal] : []),
        ]),
      });
    } catch {
      throw new Failure("Connection interrupted. Check your network.", 0);
    }
    if (res.status === 401) logout();
    const data = await res.json().catch(() => null);
    if (!res.ok)
      throw new Failure(
        data?.message || "Request failed. Check your connection.",
        res.status,
      );
    return data;
  };
}
export async function retry<T>(
  operation: () => Promise<T>,
  signal: AbortSignal,
  notify: (seconds: number) => void,
) {
  for (let i = 0; ; i++) {
    signal.throwIfAborted();
    try {
      return await operation();
    } catch (e) {
      if (
        signal.aborted ||
        !(e instanceof Failure) ||
        ![0, 408, 429, 500, 503, 504].includes(e.status) ||
        i === 3
      )
        throw e;
      const seconds = 2 ** (i + 1);
      notify(seconds);
      await new Promise<void>((resolve, reject) => {
        const timer = setTimeout(() => {
          signal.removeEventListener("abort", cancel);
          resolve();
        }, seconds * 1000);
        function cancel() {
          clearTimeout(timer);
          reject(Error("Cancelled"));
        }
        signal.addEventListener("abort", cancel, { once: true });
      });
    }
  }
}
function put(
  url: string,
  blob: Blob,
  signal: AbortSignal,
  progress: (n: number) => void,
) {
  return new Promise<string>((resolve, reject) => {
    signal.throwIfAborted();
    const xhr = new XMLHttpRequest();
    const abort = () => xhr.abort();
    signal.addEventListener("abort", abort, { once: true });
    xhr.onloadend = () => signal.removeEventListener("abort", abort);
    xhr.open("PUT", url);
    xhr.timeout = 300000;
    xhr.upload.onprogress = (e) => progress(e.loaded);
    xhr.onerror = xhr.ontimeout = () =>
      reject(
        new Failure("Storage connection failed. Check network or CORS.", 0),
      );
    xhr.onabort = () => reject(Error("Cancelled"));
    xhr.onload = () => {
      if (xhr.status !== 200) {
        const expired =
          xhr.status === 403 &&
          /Request has expired|ExpiredToken/.test(xhr.responseText);
        return reject(
          new Failure(
            "Storage rejected this part.",
            expired ? 408 : xhr.status,
          ),
        );
      }
      const etag = xhr.getResponseHeader("ETag");
      if (!etag) return reject(Error("Storage CORS must expose ETag."));
      resolve(etag);
    };
    xhr.send(blob);
  });
}
type Session = {
  id: string;
  status: string;
  chunk: number;
  completed: number[];
};
export async function transfer(
  api: Api,
  file: File,
  deviceId: string,
  max: number,
  controller: AbortController,
  show: (message: string) => void,
  resume?: string,
  remember?: (id: string) => void,
) {
  const signal = controller.signal;
  if (
    !/\.mp4$/i.test(file.name) ||
    (file.type && file.type !== "video/mp4") ||
    file.size < 12 ||
    file.size > max
  )
    throw Error("Choose an MP4 within the displayed size limit.");
  if ((await file.slice(4, 8).text()) !== "ftyp")
    throw Error("Missing MP4 file header.");
  const hash = await createSHA256();
  // Yield between bounded slices so hashing does not monopolize the UI.
  for (let offset = 0; offset < file.size; offset += 2 ** 20) {
    signal.throwIfAborted();
    hash.update(
      new Uint8Array(await file.slice(offset, offset + 2 ** 20).arrayBuffer()),
    );
    if (offset % (8 * 2 ** 20) === 0) {
      show("Hashing " + Math.floor((100 * offset) / file.size) + "%");
      await new Promise((r) => setTimeout(r, 0));
    }
  }
  const identity = { size: file.size, sha256: hash.digest("hex") };
  const requestId = crypto.randomUUID();
  let id = resume;
  const run = <T>(operation: () => Promise<T>) =>
    retry(operation, signal, (seconds) => {
      show("Temporary error. Retrying in " + seconds + "s");
      if (id)
        void api("uploads/" + id + "/abort", "POST", { reason: "RETRY" }).catch(
          () => {},
        );
    });
  const post = <T>(path: string, body?: unknown) =>
    api<T>("uploads/" + path, "POST", body, signal);
  try {
    const session = await run(() =>
      resume
        ? post<Session>(resume + "/resume", identity)
        : post<Session>("initiate", {
            ...identity,
            requestId,
            filename: file.name,
            mime: file.type,
            deviceId: deviceId || undefined,
          }),
    );
    id = session.id;
    remember?.(id);
    if (session.status !== "UPLOADING") return;
    const { chunk, completed } = session;
    const done = new Set(completed);
    let next = 1,
      confirmed = 0;
    const active = new Map<number, number>();
    const slice = (n: number) => file.slice((n - 1) * chunk, n * chunk);
    for (const n of done) confirmed += slice(n).size;
    async function lane() {
      while (next <= Math.ceil(file.size / chunk)) {
        const number = next++;
        if (done.has(number)) continue;
        const blob = slice(number);
        const etag = await run(async () => {
          const { url } = await post<{ url: string }>(id + "/presign", {
            number,
          });
          return put(url, blob, signal, (n) => {
            active.set(number, n);
            show(
              "Uploading " +
                Math.floor(
                  (100 *
                    (confirmed +
                      [...active.values()].reduce((a, b) => a + b, 0))) /
                    file.size,
                ) +
                "%",
            );
          });
        });
        await run(() => post(id + "/parts", { number, etag }));
        active.delete(number);
        confirmed += blob.size;
      }
    }
    await Promise.all([lane(), lane(), lane()]);
    show("Completing upload…");
    await run(() => post(id + "/complete"));
  } catch (e) {
    const cancelled = signal.aborted;
    controller.abort();
    if (!id && cancelled && !resume) id = requestId;
    if (id && (!resume || !(e instanceof Failure && e.status === 409)))
      await api("uploads/" + id + "/abort", "POST", {
        reason: cancelled ? "PAUSED" : "FAILED",
      }).catch(() => {});
    throw cancelled ? Error("Cancelled. Reselect the file to resume.") : e;
  }
}
