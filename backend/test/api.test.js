const request = require("supertest");
const { randomBytes, randomUUID } = require("node:crypto");
const { createApp } = require("../dist/main");
const { Db } = require("../dist/db");
const { JwtService } = require("@nestjs/jwt");

jest.setTimeout(30000);
let app, db, http;
const password = randomBytes(16).toString("hex");
const email = () => randomUUID() + "@example.org";
const admin = email(),
  viewer = email();
const camera = { name: "North", kind: "RTSP", source: "north-1" };
let a, b, v, id, org;
const call = (method, path, token) =>
  http[method]("/v1/" + path).set("Authorization", "Bearer " + token);
const register = (address) =>
  http
    .post("/v1/auth/register")
    .send({ organization: "Research", email: address, password });

beforeAll(async () => {
  if (
    new URL(process.env.DATABASE_URL).searchParams.get("schema") !==
    "phase2_test"
  )
    throw Error("Use schema=phase2_test");
  process.env.JWT_SECRET = randomBytes(32).toString("hex");
  app = await createApp();
  await app.init();
  db = app.get(Db);
  http = request(app.getHttpServer());
  a = (await register(admin).expect(201)).body.accessToken;
  b = (await register(email()).expect(201)).body.accessToken;
  org = (await call("get", "organization", a).expect(200)).body.id;
  id = (await call("post", "cameras", a).send(camera).expect(201)).body.id;
});
afterAll(async () => {
  if (app) await app.close();
});

test("OpenAPI publishes bearer security and camera contract", async () => {
  const doc = (await http.get("/docs-json").expect(200)).body;
  expect(doc.paths["/v1/cameras"].post.security).toEqual([{ bearer: [] }]);
  expect(doc.components.schemas.CameraInput.required).toContain("source");
});

test("duplicate admin rolls back the new organization", async () => {
  const count = await db.organization.count();
  await register(admin).expect(409);
  expect(await db.organization.count()).toBe(count);
});

test("authentication, password storage and role enforcement", async () => {
  await http.get("/v1/cameras").expect(401);
  await call("get", "cameras", a + "wrong").expect(401);
  const sub = app.get(JwtService).decode(a).sub;
  const expired = app.get(JwtService).sign({ sub }, { expiresIn: -1 });
  await call("get", "cameras", expired).expect(401);
  await http
    .post("/v1/auth/login")
    .send({ email: admin, password: password + "X" })
    .expect(401);
  await call("post", "users", a)
    .send({ email: viewer, password, role: "ADMIN" })
    .expect(400);
  const user = (
    await call("post", "users", a).send({ email: viewer, password }).expect(201)
  ).body;
  expect(user.role).toBe("VIEWER");
  expect(user.passwordHash).toBeUndefined();
  expect(
    (await db.user.findUnique({ where: { id: user.id } })).passwordHash,
  ).not.toContain(password);
  v = (
    await http
      .post("/v1/auth/login")
      .send({ email: viewer.toUpperCase(), password })
      .expect(200)
  ).body.accessToken;
  await call("get", "cameras/" + id, v).expect(200);
  await call("post", "cameras", v).send(camera).expect(403);
  await call("delete", "cameras/" + id, v).expect(403);
  await call("get", "users", v).expect(403);
  await call("patch", "organization", a).send({ name: "New lab" }).expect(200);
});

test("camera tenant boundaries and server-owned fields", async () => {
  await call("get", "cameras/" + id, b).expect(404);
  await call("put", "cameras/" + id, b)
    .send(camera)
    .expect(404);
  await call("delete", "cameras/" + id, b).expect(404);
  await call("post", "cameras", b)
    .send({ ...camera, orgId: org })
    .expect(400);
  await call("post", "cameras", b).send(camera).expect(201);
  await call("post", "cameras", a).send(camera).expect(409);
  expect((await call("get", "cameras", b)).body).toHaveLength(1);
});

test("camera validation, search, pagination, replacement and deletion", async () => {
  const bad = await call("get", "cameras?limit=101", a).expect(400);
  expect(bad.body).toEqual({ statusCode: 400, message: expect.any(String) });
  await call("get", "cameras/invalid", a).expect(400);
  await call("post", "cameras", a)
    .send({ ...camera, source: "rtsp://example.org" })
    .expect(400);
  const item = (
    await call("post", "cameras", a)
      .send({ ...camera, name: "South", kind: "FILE" })
      .expect(201)
  ).body;
  expect((await call("get", "cameras?kind=FILE&q=out", a)).body).toEqual([
    item,
  ]);
  const one = (await call("get", "cameras?page=1&limit=1", a)).body;
  const two = (await call("get", "cameras?page=2&limit=1", a)).body;
  expect(new Set([one[0].id, two[0].id])).toEqual(new Set([id, item.id]));
  await call("put", "cameras/" + item.id, a)
    .send({ ...camera, name: "East" })
    .expect(200);
  await call("delete", "cameras/" + item.id, a).expect(200);
  await call("get", "cameras/" + item.id, a).expect(404);
});

test("composite foreign keys protect records and camera history", async () => {
  const worker = async (token) =>
    (
      await call("post", "workers", token)
        .send({ name: "CPU", capacity: 2 })
        .expect(201)
    ).body.id;
  const workerId = await worker(a);
  const foreign = await worker(b);
  await call("post", "sessions", a)
    .send({ cameraId: id, workerId: foreign })
    .expect(409);
  const sessionId = (
    await call("post", "sessions", a)
      .send({ cameraId: id, workerId })
      .expect(201)
  ).body.id;
  const event = { sessionId, trackId: 1, label: "writing", confidence: 0.9 };
  await call("post", "events", b).send(event).expect(409);
  const eventId = (await call("post", "events", a).send(event).expect(201)).body
    .id;
  await call("post", "alerts", a)
    .send({ eventId, message: "Review" })
    .expect(201);
  await call("post", "alerts", b)
    .send({ eventId, message: "Review" })
    .expect(409);
  for (const resource of ["sessions", "events", "alerts"]) {
    expect((await call("get", resource, b)).body).toEqual([]);
    expect((await call("get", resource, a)).body).toHaveLength(1);
  }
  await call("patch", "sessions/" + sessionId + "/end", a).expect(200);
  await call("delete", "cameras/" + id, a).expect(409);
});

test("Postgres indexes and connection pool under concurrent reads", async () => {
  const indexes =
    await db.$queryRaw`SELECT indexname FROM pg_indexes WHERE schemaname=current_schema()`;
  expect(indexes.map((i) => i.indexname)).toContain(
    "Camera_orgId_createdAt_id_idx",
  );
  const rows = await Promise.all(
    Array.from(
      { length: 15 },
      () => db.$queryRaw`SELECT pg_backend_pid() AS pid FROM pg_sleep(0.05)`,
    ),
  );
  const n = new Set(rows.map((row) => row[0].pid)).size;
  expect(n).toBeGreaterThan(1);
  expect(n).toBeLessThanOrEqual(5);
});
