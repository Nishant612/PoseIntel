import { Circuit, redisOptions, secret } from "./resilience";
import {
  start,
  log,
  retries,
  operation,
  workers as healthy,
  recovery,
  shutdown,
} from "./telemetry";
import Redis from "ioredis";
import { setTimeout as sleep } from "node:timers/promises";
import { z } from "zod";
import { Db } from "./db";

const uuid = z.string().uuid();
const heartbeat = z.object({
  capacity: z.number().int().min(1).max(8),
  sources: z.record(z.enum(["FILE", "RTSP", "WEBCAM"])),
});
type Candidate = z.infer<typeof heartbeat> & { id: string; used: number };

export function selectWorker(
  workers: Candidate[],
  alias: string,
  kind: string,
) {
  return workers
    .filter((w) => w.sources[alias] === kind && w.used < w.capacity)
    .sort(
      (a, b) =>
        a.used / a.capacity - b.used / b.capacity || a.id.localeCompare(b.id),
    )[0];
}

// A stale scheduler snapshot cannot double-book a slot or replace a live lease.
const grant = `
local beat=redis.call('GET',KEYS[1])
if not beat or redis.call('EXISTS',KEYS[3],KEYS[4],KEYS[5])>0 then return 0 end
local w=cjson.decode(beat)
local job=cjson.decode(ARGV[1])
if w.sources[job.alias]~=job.kind then return 0 end
local current=redis.call('HGETALL',KEYS[2])
for i=1,#current,2 do
 if redis.call('GET',ARGV[3]..current[i])~=current[i+1] then redis.call('HDEL',KEYS[2],current[i]) end
end
if redis.call('HLEN',KEYS[2])>=w.capacity then return 0 end
if tonumber(redis.call('GET',KEYS[6]) or '0')>=job.fence then return 0 end
redis.call('SET',KEYS[6],job.fence)
redis.call('SET',KEYS[3],ARGV[1],'PX',ARGV[2])
redis.call('HSET',KEYS[2],job.cameraId,ARGV[1])
redis.call('PEXPIRE',KEYS[2],ARGV[2]*3)
return 1
`;

export class Scheduler {
  readonly prefix: string;
  private lastOwner = new Map<string, { id: string; seen: number }>();
  constructor(
    readonly db: Db,
    readonly redis: Redis,
    readonly orgId: string,
    readonly ids: string[],
    readonly ttl = 6000,
  ) {
    this.prefix = "poseintel:pool:" + uuid.parse(orgId) + ":";
    z.array(uuid).min(1).max(256).parse(ids);
    if (!Number.isInteger(ttl) || ttl < 500 || ttl > 60000)
      throw Error("Invalid lease duration");
  }
  async workers() {
    const p = this.prefix;
    const ids = await this.redis.smembers(p + "workers");
    const result: Candidate[] = [];
    for (const id of ids) {
      if (!uuid.safeParse(id).success) continue;
      const raw = await this.redis.get(p + "beat:" + id);
      if (!raw) {
        await this.redis.eval(
          "if redis.call('EXISTS',KEYS[1])==0 then return redis.call('SREM',KEYS[2],ARGV[1]) end",
          2,
          p + "beat:" + id,
          p + "workers",
          id,
        );
        continue;
      }
      const body = heartbeat.safeParse(JSON.parse(raw));
      if (!body.success) continue;
      const slots = await this.redis.hgetall(p + "slots:" + id);
      let used = 0;
      for (const [camera, job] of Object.entries(slots)) {
        if ((await this.redis.get(p + "lease:" + camera)) === job) used++;
      }
      result.push({ id, ...body.data, used });
    }
    return result;
  }
  async tick() {
    const p = this.prefix;
    const workers = await this.workers();
    healthy.set(workers.length);
    for (const worker of workers) {
      const registered = await this.db.worker.upsert({
        where: { id: worker.id },
        create: {
          orgId: this.orgId,
          id: worker.id,
          name: "pool-" + worker.id,
          capacity: worker.capacity,
        },
        update: {},
      });
      if (
        registered.orgId !== this.orgId ||
        registered.capacity !== worker.capacity
      )
        throw Error("Invalid registration");
    }
    const cameras = await this.db.camera.findMany({
      where: { orgId: this.orgId, id: { in: this.ids } },
      orderBy: { id: "asc" },
    });
    if (cameras.length !== new Set(this.ids).size)
      throw Error("Unknown camera in pool");
    for (const camera of cameras) {
      const id = camera.id;
      if (await this.redis.exists(p + "lease:" + id, p + "done:" + id)) {
        const owner = this.lastOwner.get(id);
        if (owner && workers.some((w) => w.id === owner.id))
          owner.seen = performance.now();
        continue;
      }
      const eligible = [];
      for (const w of workers)
        if (!(await this.redis.exists(p + "backoff:" + id + ":" + w.id)))
          eligible.push(w);
      const worker = selectWorker(eligible, camera.source, camera.kind);
      if (!worker) continue;
      const allocation = await this.db.allocation.create({
        data: {
          alias: camera.source,
          session: {
            create: { orgId: this.orgId, cameraId: id, workerId: worker.id },
          },
        },
      });
      const job = {
        orgId: this.orgId,
        workerId: worker.id,
        sessionId: allocation.sessionId,
        cameraId: id,
        alias: camera.source,
        kind: camera.kind,
        fence: allocation.fence,
        ttl: this.ttl,
      };
      const ok = await this.redis.eval(
        grant,
        6,
        p + "beat:" + worker.id,
        p + "slots:" + worker.id,
        p + "lease:" + id,
        p + "done:" + id,
        p + "backoff:" + id + ":" + worker.id,
        p + "fence:" + id,
        JSON.stringify(job),
        this.ttl,
        p + "lease:",
      );
      if (ok) {
        worker.used++;
        const now = performance.now();
        const previous = this.lastOwner.get(id);
        if (previous && previous.id !== worker.id) {
          const seconds = (now - previous.seen) / 1000;
          recovery.observe(seconds);
          log("reassigned", { seconds, fence: job.fence });
        }
        this.lastOwner.set(id, { id: worker.id, seen: now });
      } else await this.end(allocation.sessionId);
    }
    // Reconcile orphan sessions left by crashes without touching manually created sessions.
    const active = await this.db.session.findMany({
      where: {
        orgId: this.orgId,
        cameraId: { in: this.ids },
        endedAt: null,
        allocation: { isNot: null },
      },
    });
    for (const session of active) {
      const lease = await this.redis.get(p + "lease:" + session.cameraId);
      if (lease && JSON.parse(lease).sessionId === session.id) continue;
      if (Date.now() - session.createdAt.getTime() > this.ttl)
        await this.end(session.id);
    }
  }
  async end(id: string) {
    await this.db.session.updateMany({
      where: { id, orgId: this.orgId, endedAt: null },
      data: { endedAt: new Date() },
    });
  }
  async status() {
    const workers = await this.workers();
    const registered = await this.db.worker.findMany({
      where: { orgId: this.orgId, name: { startsWith: "pool-" } },
    });
    const assignments = [];
    for (const cameraId of this.ids) {
      const raw = await this.redis.get(this.prefix + "lease:" + cameraId);
      assignments.push(
        raw
          ? {
              ...JSON.parse(raw),
              remainingMs: await this.redis.pttl(
                this.prefix + "lease:" + cameraId,
              ),
            }
          : {
              cameraId,
              state: (await this.redis.exists(this.prefix + "done:" + cameraId))
                ? "completed"
                : "waiting",
            },
      );
    }
    return {
      workers: registered.map((w) => {
        const live = workers.find((x) => x.id === w.id);
        return {
          id: w.id,
          healthy: !!live,
          capacity: w.capacity,
          active: live?.used ?? 0,
        };
      }),
      assignments,
    };
  }
}

export async function main(signal?: AbortSignal) {
  const orgId = uuid.parse(process.env.POSEINTEL_ORG_ID);
  const ids = z
    .array(uuid)
    .min(1)
    .parse(process.env.POSEINTEL_CAMERA_IDS?.split(",").map((x) => x.trim()));
  const db = new Db();
  const redis = new Redis(
    z.string().min(1).parse(secret("REDIS_URL")),
    redisOptions,
  );
  redis.on("error", () => log("redis_unavailable"));
  let stopping = false;
  const stop = () => {
    stopping = true;
  };
  try {
    const scheduler = new Scheduler(db, redis, orgId, ids);
    if (process.argv.includes("--status")) {
      console.log(JSON.stringify(await scheduler.status(), null, 2));
      return;
    }
    start("scheduler", 9466);
    process.once("SIGINT", stop);
    process.once("SIGTERM", stop);
    const circuit = new Circuit();
    while (!stopping && !signal?.aborted) {
      try {
        await circuit.run(() =>
          operation("scheduler.tick", () => scheduler.tick()),
        );
      } catch {
        retries.labels("scheduler").inc();
        log("scheduling_failed");
      }
      await sleep(400 + Math.random() * 200);
    }
  } finally {
    process.off("SIGINT", stop);
    process.off("SIGTERM", stop);
    redis.disconnect();
    await shutdown();
    await db.$disconnect();
  }
}
if (require.main === module)
  main().catch(() => {
    log("scheduler_start_failed");
    process.exitCode = 1;
  });
