const Redis = require("ioredis");
const { randomUUID } = require("node:crypto");
const { setTimeout: sleep } = require("node:timers/promises");
const { Db } = require("../dist/db");
const { Scheduler, selectWorker } = require("../dist/scheduler");
const { project } = require("../dist/projection");

test("policy excludes unsupported or full workers and compares fractional load", () => {
  const w = (id, used, capacity, kind = "FILE") => ({
    id,
    used,
    capacity,
    sources: { north: kind },
  });
  const workers = [
    w("a", 0, 3, "RTSP"),
    w("b", 2, 2),
    w("c", 1, 2),
    w("d", 2, 6),
  ];
  expect(selectWorker(workers, "north", "FILE").id).toBe("d");
  expect(selectWorker(workers, "south", "FILE")).toBeUndefined();
});

const suite =
  process.env.POSEINTEL_TEST_REDIS === "1" ? describe : describe.skip;
suite("distributed ownership", () => {
  let db, redis, org, prefix, ids;
  async function register(id, capacity = 1) {
    await redis.sadd(prefix + "workers", id);
    await redis.set(
      prefix + "beat:" + id,
      JSON.stringify({ capacity, sources: { north: "FILE", south: "FILE" } }),
      "PX",
      30000,
    );
  }
  beforeAll(async () => {
    if (
      new URL(process.env.DATABASE_URL).searchParams.get("schema") !==
      "phase2_test"
    )
      throw Error("test schema only");
    db = new Db();
    redis = new Redis(process.env.REDIS_URL);
    org = (await db.organization.create({ data: { name: "Pool test" } })).id;
    prefix = "poseintel:pool:" + org + ":";
    ids = [];
    for (const alias of ["north", "south"]) {
      ids.push(
        (
          await db.camera.create({
            data: { orgId: org, name: alias, source: alias, kind: "FILE" },
          })
        ).id,
      );
    }
  });
  afterEach(async () => {
    let cursor = "0";
    do {
      const [next, keys] = await redis.scan(cursor, "MATCH", prefix + "*");
      cursor = next;
      if (keys.length) await redis.del(...keys);
    } while (cursor !== "0");
  });
  afterAll(async () => {
    redis?.disconnect();
    await db?.$disconnect();
  });
  test("competing schedulers cannot overbook and adding a replica preserves affinity", async () => {
    const first = randomUUID();
    await register(first);
    const s = new Scheduler(db, redis, org, ids, 10000);
    await s.tick();
    const original = (await s.status()).assignments.find((a) => a.sessionId);
    expect(original.workerId).toBe(first);
    expect(
      (await s.status()).assignments.filter((a) => a.sessionId),
    ).toHaveLength(1);
    const extra = randomUUID();
    await register(extra);
    await Promise.all([
      s.tick(),
      new Scheduler(db, redis, org, ids, 10000).tick(),
    ]);
    const { assignments, workers } = await s.status();
    expect(workers.filter((w) => w.healthy && w.active === 1)).toHaveLength(2);
    expect(
      assignments.find((a) => a.cameraId === original.cameraId).fence,
    ).toBe(original.fence);
    expect(new Set(assignments.map((a) => a.workerId))).toEqual(
      new Set([first, extra]),
    );
  });
  test("expired worker gives way to a fresh session with a higher fence", async () => {
    const first = randomUUID(),
      other = randomUUID();
    await register(first);
    const scheduler = new Scheduler(db, redis, org, [ids[0]], 1000);
    await scheduler.tick();
    const old = (await scheduler.status()).assignments[0];
    await register(other);
    await redis.pexpire(prefix + "beat:" + first, 100);
    await sleep(1150);
    await scheduler.tick();
    const { workers, assignments } = await scheduler.status();
    const next = assignments[0];
    expect(workers.find((w) => w.id === first).healthy).toBe(false);
    expect(next.workerId).toBe(other);
    expect(next.sessionId).not.toBe(old.sessionId);
    expect(next.fence).toBeGreaterThan(old.fence);
    const previous = await db.session.findUnique({
      where: { id: old.sessionId },
    });
    expect(previous.endedAt).not.toBeNull();
    const event = {
      type: "camera",
      v: 1,
      orgId: org,
      sessionId: old.sessionId,
      id: randomUUID(),
      workerId: first,
      cameraId: ids[0],
      alias: old.alias,
      at: new Date().toISOString(),
      state: "running",
      fence: old.fence,
    };
    await expect(
      project(db, "storage", { ...event, fence: next.fence }),
    ).rejects.toThrow("Allocation mismatch");
    await project(db, "storage", event);
    expect(await db.streamMessage.count({ where: { id: event.id } })).toBe(1);
  });
  test("foreign and unregistered cameras cannot be scheduled", async () => {
    const scheduler = new Scheduler(db, redis, org, [randomUUID()]);
    await expect(scheduler.tick()).rejects.toThrow("Unknown camera");
  });
});
