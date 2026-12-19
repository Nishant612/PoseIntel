// Only the disposable project created by test-phase7.ps1 may be paused.
const { execFileSync } = require("node:child_process");
const assert = require("node:assert/strict");
const { randomUUID, randomBytes } = require("node:crypto");
const Redis = require("ioredis");
const { setTimeout: sleep } = require("node:timers/promises");
const { createApp } = require("../dist/main");
const { redisOptions } = require("../dist/resilience");
const { Db } = require("../dist/db");
const { Consumer } = require("../dist/consumer");
const { project: write } = require("../dist/projection");
const request = require("supertest");
async function main() {
  const project = process.env.POOL_TEST_PROJECT;
  assert.match(project, /^poseintelphase5p7[a-f0-9]{12}$/);
  for (const k of ["DATABASE_URL", "REDIS_URL"])
    assert.equal(new URL(process.env[k]).hostname, "127.0.0.1");
  const docker = (...args) =>
    execFileSync("docker", ["compose", "-p", project, ...args], {
      timeout: 20000,
      stdio: "pipe",
    });
  process.env.JWT_SECRET = randomBytes(32).toString("hex");
  const app = await createApp();
  await app.init();
  const http = request(app.getHttpServer());
  const redis = new Redis(process.env.REDIS_URL, redisOptions);
  redis.on("error", () => {});
  try {
    await http.get("/health/ready").expect(200);
    const key = randomUUID();
    await redis.set(key, "retained", "EX", 120);
    const db = app.get(Db);
    const orgId = (
      await db.organization.create({ data: { name: "Fault test" } })
    ).id;
    const workerId = (
      await db.worker.create({ data: { orgId, name: "Replay", capacity: 1 } })
    ).id;
    const record = {
      v: 1,
      id: randomUUID(),
      at: new Date().toISOString(),
      type: "worker",
      state: "offline",
      orgId,
      workerId,
    };
    const stream = "test:" + randomUUID();
    const consumer = new Consumer(
      redis,
      (group, body) => write(db, group, body),
      { key: stream, idle: 100, attempts: 1, keep: 60000, deadLimit: 5 },
    );
    await consumer.init();
    await redis.xadd(stream, "*", "body", JSON.stringify(record));
    for (const service of ["postgres", "redis"]) {
      docker("pause", service);
      try {
        const start = Date.now();
        if (service === "postgres") {
          await Promise.all([
            http.get("/health/ready").timeout(12000).expect(503),
            assert.rejects(consumer.tick("storage"), (e) => {
              console.log("Projection failure", e.code ?? e.name);
              return true;
            }),
          ]);
          assert.equal((await redis.xpending(stream, "storage"))[0], 1);
          assert.equal(await redis.xlen(stream + ":dead"), 0);
          await http.get("/health/live").expect(200);
        } else await assert.rejects(redis.get(key), /timed?\s*out/i);
        const elapsed = Date.now() - start;
        assert(elapsed < 12000);
        console.log(service, "failure detected in", elapsed, "ms");
      } finally {
        docker("unpause", service);
      }
      await sleep(1200);
      if (service === "postgres") {
        await http.get("/health/ready").expect(200);
        await consumer.tick("storage");
        assert.equal(
          await db.streamMessage.count({ where: { id: record.id } }),
          1,
        );
        assert.equal((await redis.xpending(stream, "storage"))[0], 0);
        console.log("Pending event reclaimed and committed once");
      } else assert.equal(await redis.get(key), "retained");
      console.log(service, "recovered");
    }
  } finally {
    redis.disconnect();
    await app.close();
  }
}
main().catch((e) => {
  console.error(e.message);
  process.exitCode = 1;
});
