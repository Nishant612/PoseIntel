const request = require("supertest");
const { randomUUID } = require("node:crypto");
const { createApp } = require("../dist/main");
const { ensureAdmin } = require("../dist/bootstrap");
const { Db } = require("../dist/db");
jest.setTimeout(30000);
test("private setup creates one admin, never changes passwords, and restricts invited viewers", async () => {
  if (
    new URL(process.env.DATABASE_URL).searchParams.get("schema") !==
    "phase2_test"
  )
    throw Error("Test schema required");
  process.env.JWT_SECRET = randomUUID();
  process.env.PRIVATE_DEMO = "1";
  const admin = {
    email: randomUUID() + "@example.org",
    password: randomUUID(),
  };
  process.env.ADMIN_EMAIL = admin.email;
  process.env.ADMIN_PASSWORD = admin.password;
  const app = await createApp();
  try {
    await app.init();
    const db = app.get(Db),
      http = request(app.getHttpServer());
    await ensureAdmin(db);
    process.env.ADMIN_PASSWORD = randomUUID();
    await ensureAdmin(db);
    await http.post("/v1/auth/login").send(admin).expect(200);
    const viewer = {
      email: randomUUID() + "@example.org",
      password: randomUUID(),
      inviteCode: randomUUID(),
    };
    await http.post("/v1/auth/join").send(viewer).expect(403);
    process.env.VIEWER_INVITE_CODE = viewer.inviteCode;
    await http
      .post("/v1/auth/join")
      .send({ ...viewer, inviteCode: randomUUID() })
      .expect(403);
    await http
      .post("/v1/auth/join")
      .send({ ...viewer, role: "ADMIN" })
      .expect(400);
    const { body } = await http.post("/v1/auth/join").send(viewer).expect(201);
    await http
      .post("/v1/devices")
      .set("Authorization", "Bearer " + body.accessToken)
      .send({})
      .expect(403);
    const account = await db.user.findUnique({
      where: { email: viewer.email },
    });
    expect(account.orgId).toEqual(
      (await db.user.findUnique({ where: { email: admin.email } })).orgId,
    );
    expect(account.role).toEqual("VIEWER");
    process.env.ADMIN_EMAIL = viewer.email;
    await expect(ensureAdmin(db)).rejects.toThrow();
  } finally {
    await app.close();
  }
});
