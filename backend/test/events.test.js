const Redis = require("ioredis");
const { randomUUID } = require("node:crypto");
const { execFileSync } = require("node:child_process");
const path = require("node:path");
const { Db } = require("../dist/db");
const { Consumer, settings } = require("../dist/consumer");
const { project, groups } = require("../dist/projection");
const wait = (ms) => new Promise((r) => setTimeout(r, ms));

jest.setTimeout(120000);
const suite =
  process.env.POSEINTEL_TEST_REDIS === "1" ? describe : describe.skip;
suite("PostgreSQL + Redis Streams", () => {
  let db, redis, base, binding, key, consumer, config;
  const apply = (g, m) => project(db, g, m);
  const send = (m) => redis.xadd(key, "*", "body", JSON.stringify(m));
  const pending = async (group) => (await redis.xpending(key, group))[0];
  const drain = async () => {
    for (const g of groups) while (await consumer.tick(g)) {}
  };
  beforeAll(async () => {
    if (
      new URL(process.env.DATABASE_URL).searchParams.get("schema") !==
      "phase2_test"
    )
      throw Error("Test schema only");
    db = new Db();
    redis = new Redis(process.env.REDIS_URL, { maxRetriesPerRequest: 1 });
    const orgId = (
      await db.organization.create({ data: { name: "events test" } })
    ).id;
    const workerId = (
      await db.worker.create({ data: { orgId, name: "worker", capacity: 1 } })
    ).id;
    const cameraId = (
      await db.camera.create({
        data: { orgId, source: "north", kind: "FILE", name: "cam" },
      })
    ).id;
    const sessionId = (
      await db.session.create({ data: { orgId, workerId, cameraId } })
    ).id;
    binding = { orgId, workerId, sessionId };
    base = {
      v: 1,
      at: new Date().toISOString(),
      ...binding,
      alias: "north",
      type: "behavior",
      label: "writing",
      confidence: 0.9,
      sequence: 5,
      trackId: 0,
    };
  });
  beforeEach(async () => {
    key = "test:" + randomUUID();
    config = {
      ...settings(),
      key,
      idle: 50,
      attempts: 2,
      keep: 1,
      deadLimit: 10,
    };
    consumer = new Consumer(redis, apply, config);
    await consumer.init();
  });
  afterEach(async () => {
    if (redis && key) await redis.del(key, key + ":dead");
  });
  afterAll(async () => {
    redis?.disconnect();
    await db?.$disconnect();
  });

  test("lost ACK after commit, reclaim by another owner, duplicate behavior and alert", async () => {
    const id = randomUUID(),
      body = { ...base, id };
    const msgId = await send(body);
    const [, entries] = (
      await redis.xreadgroup("GROUP", "storage", "crashed", "STREAMS", key, ">")
    )[0];
    await apply("storage", body);
    expect(await pending("storage")).toBe(1);
    await wait(70);
    await consumer.tick("storage");
    expect(await pending("storage")).toBe(0);
    await send(body);
    const alert = {
      ...binding,
      v: 1,
      at: base.at,
      id: randomUUID(),
      alias: "north",
      type: "alert",
      behaviorId: id,
      message: "Review",
    };
    await send(alert);
    await send(alert);
    await drain();
    expect(await db.behaviorEvent.count({ where: { id } })).toBe(1);
    expect(await db.alert.count({ where: { eventId: id } })).toBe(1);
    expect(
      (
        await db.behaviorCount.findFirstOrThrow({
          where: { orgId: binding.orgId, label: "writing" },
        })
      ).total,
    ).toBe(1);
    expect(entries[0][0]).toBe(msgId);
    for (const g of groups) expect(await pending(g)).toBe(0);
  });

  test("invalid versions, fields and tenant mixup are quarantined after bounded delivery", async () => {
    const foreign = (
      await db.organization.create({ data: { name: "foreign" } })
    ).id;
    const id = randomUUID();
    await send({ ...base, id, v: 2 });
    await send({ ...base, id, orgId: foreign });
    await send({ ...base, id, unexpected: "extra" });
    await consumer.tick("storage");
    expect(await pending("storage")).toBe(3);
    await wait(75);
    await consumer.tick("storage");
    expect(await pending("storage")).toBe(0);
    const dead = await redis.xrange(key + ":dead", "-", "+");
    expect(dead).toHaveLength(3);
    expect(dead.every(([, f]) => f[f.indexOf("attempts") + 1] === "2")).toBe(
      true,
    );
    expect(await db.streamMessage.count({ where: { id } })).toBe(0);
  });

  test("failed transaction recovers and retention protects pending and unread deliveries", async () => {
    const id = randomUUID();
    await send({ ...base, id, label: "distracted" });
    const failing = new Consumer(
      redis,
      async () => {
        throw Error("unavailable");
      },
      config,
    );
    await failing.tick("storage");
    await wait(70);
    await consumer.trim();
    expect(await redis.xlen(key)).toBe(1);
    await consumer.tick("storage");
    await consumer.trim();
    expect(await redis.xlen(key)).toBe(1);
    expect(await pending("storage")).toBe(0);
    await drain();
    await wait(10);
    await send({ ...base, id: randomUUID() });
    await drain();
    await consumer.trim();
    expect(await redis.xlen(key)).toBe(1);
    expect(await redis.xlen(key + ":dead")).toBe(0);
  });

  test("reused UUID with changed content fails without changing original", async () => {
    const id = randomUUID();
    await apply("storage", { ...base, id });
    await expect(
      apply("storage", { ...base, id, label: "writing", confidence: 0 }),
    ).rejects.toThrow("UUID collision");
    expect(
      (await db.behaviorEvent.findUnique({ where: { id } })).confidence,
    ).toBe(0.9);
  });

  test("a stale owner cannot ACK work reclaimed by another consumer", async () => {
    await send({ ...base, id: randomUUID() });
    const [entry] = (
      await redis.xreadgroup(
        "GROUP",
        "storage",
        consumer.name,
        "STREAMS",
        key,
        ">",
      )
    )[0][1];
    await wait(70);
    await redis.xautoclaim(key, "storage", "replacement", config.idle, "0-0");
    await consumer.process("storage", entry);
    expect(await pending("storage")).toBe(1);
    await wait(70);
    await consumer.tick("storage");
    expect(await pending("storage")).toBe(0);
  });

  test("an early alert rolls back and succeeds after its parent commits", async () => {
    const id = randomUUID(),
      behaviorId = randomUUID();
    await send({
      ...binding,
      v: 1,
      at: base.at,
      id,
      alias: "north",
      type: "alert",
      behaviorId,
      message: "Review",
    });
    await consumer.tick("alerts");
    expect(await pending("alerts")).toBe(1);
    expect(await db.streamMessage.count({ where: { id } })).toBe(0);
    await send({ ...base, id: behaviorId });
    await consumer.tick("storage");
    await wait(70);
    await consumer.tick("alerts");
    expect(await pending("alerts")).toBe(0);
    expect(await db.alert.count({ where: { id } })).toBe(1);
  });

  test("dead letter cap is enforced even for non-JSON stream input", async () => {
    const small = new Consumer(redis, apply, {
      ...config,
      attempts: 1,
      deadLimit: 1,
    });
    await redis.xadd(key, "*", "body", "broken");
    const last = await redis.xadd(key, "*", "invalid", "bad field");
    await small.tick("storage");
    const dead = await redis.xrange(key + ":dead", "-", "+");
    expect(dead).toHaveLength(1);
    expect(dead[0][1]).toContain(last);
    expect(await pending("storage")).toBe(0);
  });
  test("real Python stream produces valid lifecycle and prediction records", async () => {
    const cwd = path.resolve(__dirname, "../../Posture Detection");
    execFileSync(
      process.env.PYTHON || "python",
      [
        "-B",
        "-c",
        "import runpy;runpy.run_path('tests/publish_sample.py',run_name='__main__')",
      ],
      {
        cwd,
        timeout: 90000,
        env: {
          ...process.env,
          EVENT_STREAM: key,
          TEST_BINDING: JSON.stringify(binding),
        },
      },
    );
    const bodies = (await redis.xrange(key, "-", "+")).map(([, fields]) =>
      JSON.parse(fields[1]),
    );
    expect(bodies.map((m) => m.type)).toEqual(
      expect.arrayContaining(["camera", "worker", "behavior"]),
    );
    expect(
      bodies.filter((m) => m.type === "worker").map((m) => m.state),
    ).toEqual(["online", "offline"]);
    await drain();
    for (const g of groups) expect(await pending(g)).toBe(0);
    expect(
      await db.streamMessage.count({
        where: { id: { in: bodies.map((m) => m.id) } },
      }),
    ).toBe(bodies.length);
    expect(await redis.xlen(key + ":dead")).toBe(0);
  });
});
