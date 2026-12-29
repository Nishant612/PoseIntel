const request = require("supertest");
const { Readable } = require("node:stream");
const { randomBytes, randomUUID, createHash } = require("node:crypto");
const { createApp } = require("../dist/main");
const { Storage } = require("../dist/ingestion/storage");
const { Db } = require("../dist/db");
const { Jobs } = require("../dist/ingestion/jobs");
const { ServiceUnavailableException } = require("@nestjs/common");
const inference = require("../dist/ingestion/analyze");
const { verifiedStream, Corrupt } = require("../dist/ingestion/integrity");

jest.setTimeout(30000);
let app, http, db, storage, token, foreign;
const file = Buffer.from("0000ftypmp42test");
const hash = (b) => createHash("sha256").update(b).digest("hex");
const identity = { sha256: hash(file), size: file.length };
const input = { ...identity, filename: "recording.mp4", mime: "video/mp4" };
const part = { number: 1, etag: '"opaque"' };
const call = (method, url, auth = token) =>
  http[method]("/v1/" + url).set("Authorization", "Bearer " + auth);
const post = (url, body) => call("post", url).send(body);
const read = (b) => ({
  ContentLength: b.length,
  Body: Readable.from([b.subarray(0, 5), b.subarray(5)]),
});
async function wait(id, key, value) {
  for (let i = 0; i < 100; i++) {
    const video = await db.video.findUnique({ where: { id } });
    if (video[key] === value) return video;
    await new Promise((r) => setTimeout(r, 25));
  }
  throw Error("Timed out waiting for " + value);
}
beforeAll(async () => {
  if (
    new URL(process.env.DATABASE_URL).searchParams.get("schema") !==
    "phase2_test"
  )
    throw Error("Use an isolated phase2_test schema");
  process.env.JWT_SECRET = randomBytes(32).toString("hex");
  delete process.env.S3_BUCKET;
  app = await createApp();
  await app.init();
  db = app.get(Db);
  http = request(app.getHttpServer());
  storage = app.get(Storage);
  storage.create = jest.fn(async () => randomUUID());
  storage.list = jest.fn(async () => [part]);
  storage.complete = jest.fn(async () => ({}));
  storage.remove = jest.fn(async () => {});
  storage.read = jest.fn(async () => read(file));
  const register = async () =>
    (
      await http
        .post("/v1/auth/register")
        .send({
          email: randomUUID() + "@example.org",
          password: randomBytes(16).toString("hex"),
          organization: "Lab",
        })
        .expect(201)
    ).body.accessToken;
  token = await register();
  foreign = await register();
});
afterAll(async () => {
  if (app) await app.close();
});
test("reject anonymous requests, invalid type and excessive size", async () => {
  await http.get("/v1/videos").expect(401);
  await post("uploads/initiate", { ...input, filename: "a.exe" }).expect(400);
  await post("uploads/initiate", { ...input, size: 2 ** 41 }).expect(400);
  expect(storage.create).not.toHaveBeenCalled();
});
test("inventory, ownership, interrupted transfer, reconciliation, exact metrics and duplicate prevention", async () => {
  const device = {
    name: "Lab camera",
    type: "Webcam",
    location: "Desk",
    firmware: "1",
  };
  const { id: deviceId } = (await post("devices", device).expect(201)).body;
  await call("patch", "devices/" + deviceId)
    .send({ ...device, name: "North" })
    .expect(200);
  const { id } = (
    await post("uploads/initiate", { ...input, deviceId }).expect(201)
  ).body;
  const url = "uploads/" + id + "/";
  await call("get", "videos/" + id, foreign).expect(404);
  await call("post", url + "presign", foreign)
    .send({ number: 1 })
    .expect(404);
  await post("uploads/initiate", input).expect(409);
  await post(url + "abort", { reason: "PAUSED" }).expect(201);
  await post(url + "resume", { ...identity, size: 20 }).expect(409);
  const resumed = (await post(url + "resume", identity).expect(201)).body;
  expect(resumed.completed).toEqual([1]);
  await post(url + "parts", part).expect(201);
  await post(url + "parts", part).expect(201);
  expect(await db.uploadPart.count({ where: { videoId: id } })).toBe(1);
  await post(url + "complete").expect(202);
  await wait(id, "status", "READY");
  await post(url + "complete").expect(202);
  expect(storage.complete).toHaveBeenCalledTimes(1);
  expect((await call("get", "devices")).body[0].lastActivity).toBeTruthy();
  const list = (await call("get", "videos?search=record&deviceId=" + deviceId))
    .body;
  expect(list.items[0].device.name).toBe("North");
  const metrics = (await call("get", "dashboard").expect(200)).body;
  expect(metrics).toMatchObject({
    ready: 1,
    total: 1,
    failed: 0,
    storage: file.length,
    rate: 100,
  });
  expect(metrics.activity[6].n).toBe(1);
  await call("delete", "devices/" + deviceId).expect(200);
  await call("delete", "videos/" + id).expect(200);
});
test("corrupt stored bytes block analysis, manual retry can recover", async () => {
  const { id } = (await post("uploads/initiate", input).expect(201)).body;
  storage.read.mockResolvedValueOnce(read(Buffer.from("0000ftypmp42xxxx")));
  await post("uploads/" + id + "/complete").expect(202);
  await wait(id, "status", "INTEGRITY_FAILED");
  await post("videos/" + id + "/analyze").expect(409);
  await post("uploads/" + id + "/resume", identity).expect(201);
  await post("uploads/" + id + "/complete").expect(202);
  await wait(id, "status", "READY");
  await call("delete", "videos/" + id).expect(200);
});
test("analysis failure, retry, simultaneous and completed duplicate exclusion", async () => {
  const { id } = (await post("uploads/initiate", input).expect(201)).body;
  await post("uploads/" + id + "/complete").expect(202);
  await wait(id, "status", "READY");
  const url = "videos/" + id + "/analyze";
  const spy = jest
    .spyOn(inference, "analyze")
    .mockRejectedValueOnce(Error("crash"));
  await post(url).expect(202);
  await wait(id, "job", "FAILED");
  let finish;
  spy.mockImplementationOnce(
    () =>
      new Promise((resolve) => {
        finish = resolve;
      }),
  );
  await post(url).expect(202);
  await post(url).expect(409);
  finish({ frames: 2, samples: 1, counts: { writing: 1 } });
  const result = await wait(id, "job", "DONE");
  expect(result.results.samples).toBe(1);
  storage.playback = jest.fn(async () => "signed-fixture");
  await call("get", "videos/" + id + "/playback", foreign).expect(404);
  expect(storage.playback).not.toHaveBeenCalled();
  await call("get", "videos/" + id + "/playback").expect(200);
  expect(storage.playback).toHaveBeenCalledTimes(1);
  await post(url).expect(409);
  spy.mockRestore();
  await call("delete", "videos/" + id).expect(200);
});
test("storage failure persists and database failure returns unavailable", async () => {
  storage.create.mockRejectedValueOnce(
    new ServiceUnavailableException("Storage unavailable"),
  );
  await post("uploads/initiate", input).expect(503);
  const v = (await call("get", "videos")).body.items[0];
  expect(v.status).toBe("FAILED");
  await call("delete", "videos/" + v.id).expect(200);
  const query = jest
    .spyOn(db, "$queryRaw")
    .mockRejectedValueOnce(Error("database offline"));
  await http.get("/health/ready").expect(503);
  query.mockRestore();
});
test("size mismatch and invalid signature rejected independently", async () => {
  await expect(
    verifiedStream({ read: async () => read(file) }, { ...identity, size: 17 }),
  ).rejects.toThrow(Corrupt);
  const invalid = Buffer.alloc(16);
  await expect(
    verifiedStream(
      { read: async () => read(invalid) },
      { size: 16, sha256: hash(invalid) },
    ),
  ).rejects.toThrow(Corrupt);
});
test("restart does not silently replay jobs", async () => {
  const { id } = (await post("uploads/initiate", input).expect(201)).body;
  await db.video.update({ where: { id }, data: { status: "VERIFYING" } });
  process.env.S3_BUCKET = "fixture";
  try {
    await app.get(Jobs).onModuleInit();
  } finally {
    delete process.env.S3_BUCKET;
  }
  await wait(id, "status", "FAILED");
  await call("delete", "videos/" + id).expect(200);
});
