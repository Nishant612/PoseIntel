const request = require("supertest");
const { randomUUID, randomBytes } = require("node:crypto");
const { createApp } = require("../dist/main");
const { Db } = require("../dist/db");
const { Circuit, OpenCircuit, redisOptions } = require("../dist/resilience");
const { anonymous } = require("../dist/resources");
const { project } = require("../dist/projection");
const { expire } = require("../dist/retention");
const { Consumer } = require("../dist/consumer");
const { Prisma } = require("@prisma/client");
jest.setTimeout(30000);
test("shared circuit admits one recovery probe and caps jitter", async () => {
  jest.useFakeTimers();
  try {
    const c = new Circuit();
    const fail = jest.fn(async () => {
      throw Error("offline");
    });
    for (let i = 0; i < 3; i++)
      await expect(c.run(fail)).rejects.toThrow("offline");
    await expect(c.run(fail)).rejects.toBeInstanceOf(OpenCircuit);
    expect(fail).toHaveBeenCalledTimes(3);
    jest.advanceTimersByTime(5000);
    const probe = c.run(async () => 42);
    await expect(c.run(fail)).rejects.toBeInstanceOf(OpenCircuit);
    expect(await probe).toBe(42);
    expect(await c.run(async () => 1)).toBe(1);
    for (let i = 1; i <= 100; i++) {
      const cap = Math.min(5000, 100 * 2 ** i);
      expect(redisOptions.retryStrategy(i)).toBeGreaterThanOrEqual(cap / 2);
      expect(redisOptions.retryStrategy(i)).toBeLessThanOrEqual(cap);
    }
  } finally {
    jest.useRealTimers();
  }
});
test("session slots do not link across sessions and organizations", () => {
  const item = { orgId: randomUUID(), sessionId: randomUUID(), trackId: 1 };
  const id = anonymous(item).anonymousSlot;
  expect(id).toHaveLength(24);
  for (const k of ["orgId", "sessionId"])
    expect(anonymous({ ...item, [k]: randomUUID() }).anonymousSlot).not.toBe(
      id,
    );
});
test("database outage leaves delivery pending even at last attempt", async () => {
  const redis = { eval: jest.fn() };
  const failure = new Prisma.PrismaClientKnownRequestError("down", {
    code: "P1001",
    clientVersion: "6",
  });
  const c = new Consumer(
    redis,
    async () => {
      throw failure;
    },
    { attempts: 1 },
  );
  const body = {
    v: 1,
    id: randomUUID(),
    orgId: randomUUID(),
    workerId: randomUUID(),
    type: "worker",
    state: "offline",
    at: new Date().toISOString(),
  };
  await expect(
    c.process("storage", ["1-0", ["body", JSON.stringify(body)]]),
  ).rejects.toBe(failure);
  expect(redis.eval).not.toHaveBeenCalled();
});
describe("isolated database", () => {
  let app, db, http;
  beforeAll(async () => {
    if (
      new URL(process.env.DATABASE_URL).searchParams.get("schema") !==
      "phase2_test"
    )
      throw Error("test schema only");
    process.env.JWT_SECRET = randomBytes(32).toString("hex");
    app = await createApp();
    await app.init();
    db = app.get(Db);
    http = request(app.getHttpServer());
  });
  afterAll(async () => {
    if (app) await app.close();
  });
  test("tenant retention is dry-run by default and replay safe", async () => {
    async function fixture() {
      const orgId = (await db.organization.create({ data: { name: "Test" } }))
        .id;
      const workerId = (
        await db.worker.create({ data: { orgId, name: "w", capacity: 1 } })
      ).id;
      const cameraId = (
        await db.camera.create({
          data: { orgId, name: "cam", source: "cam", kind: "FILE" },
        })
      ).id;
      const sessionId = (
        await db.session.create({ data: { workerId, cameraId, orgId } })
      ).id;
      const body = {
        v: 1,
        id: randomUUID(),
        orgId,
        workerId,
        sessionId,
        alias: "cam",
        type: "behavior",
        sequence: 1,
        trackId: 0,
        label: "writing",
        confidence: 0.8,
        at: new Date(Date.now() - 3 * 86400000).toISOString(),
      };
      await project(db, "analytics", body);
      await db.alert.create({
        data: { orgId, eventId: body.id, message: "test" },
      });
      return body;
    }
    const a = await fixture(),
      b = await fixture();
    const count = (orgId) => db.behaviorEvent.count({ where: { orgId } });
    expect((await expire(db, a.orgId, 1)).events).toBe(1);
    expect(await count(a.orgId)).toBe(1);
    await expect(
      project(db, "storage", { ...a, id: randomUUID(), orgId: b.orgId }),
    ).rejects.toThrow();
    expect(await expire(db, a.orgId, 1, true)).toMatchObject({
      events: 1,
      alerts: 1,
      messages: 1,
    });
    await project(db, "analytics", a);
    expect(await count(a.orgId)).toBe(0);
    expect(await count(b.orgId)).toBe(1);
    expect((await expire(db, a.orgId, 1)).messages).toBe(0);
  });
  test("redacted audit, public probes and bounded login requests", async () => {
    const audit = jest.spyOn(console, "info").mockImplementation(() => {});
    try {
      const value = randomUUID();
      for (let i = 0; i < 20; i++)
        await http.post("/v1/auth/login").send({ password: value }).expect(400);
      await http
        .post("/v1/auth/login")
        .expect("Retry-After", /\d+/)
        .expect(429);
      await http.get("/health/live").expect(200);
      await http.get("/health/ready").expect(200);
      const logs = JSON.stringify(audit.mock.calls);
      expect(logs).toContain("audit");
      expect(logs).not.toContain(value);
    } finally {
      audit.mockRestore();
    }
  });
});

test("secret file takes precedence and cannot silently fall back", () => {
  const { secret } = require("../dist/resilience");
  const fs = require("node:fs"),
    os = require("node:os"),
    path = require("node:path");
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "pose-key-"));
  const file = path.join(dir, "test.key");
  try {
    process.env.TEST_KEY_FILE = file;
    process.env.TEST_KEY = "fallback";
    expect(() => secret("TEST_KEY")).toThrow();
    fs.writeFileSync(file, "fixture\n");
    expect(secret("TEST_KEY")).toBe("fixture");
  } finally {
    delete process.env.TEST_KEY_FILE;
    delete process.env.TEST_KEY;
    if (fs.existsSync(file)) fs.unlinkSync(file);
    fs.rmdirSync(dir);
  }
});
