// Start an isolated pair of replicas against the configured local test services.
// Use an isolated Compose project with no existing worker containers.
const assert = require("node:assert/strict");
const { execFileSync } = require("node:child_process");
const { randomUUID } = require("node:crypto");
const { setTimeout: sleep } = require("node:timers/promises");
const path = require("node:path");
const Redis = require("ioredis");
const { Db } = require("../dist/db");
const { Scheduler } = require("../dist/scheduler");
const { Consumer } = require("../dist/consumer");
const { project, groups } = require("../dist/projection");

async function main() {
  const url = new URL(process.env.DATABASE_URL);
  const projectName = process.env.POOL_TEST_PROJECT;
  assert.equal(url.searchParams.get("schema"), "phase2_test");
  assert.equal(url.hostname, "127.0.0.1");
  assert.equal(new URL(process.env.REDIS_URL).hostname, "127.0.0.1");
  assert.match(projectName, /^poseintelphase5[a-z0-9]*$/);
  const db = new Db();
  const redis = new Redis(process.env.REDIS_URL);
  const root = path.resolve(__dirname, "../..");
  const key = "pooltest:" + randomUUID();
  let paused,
    started = false;
  const env = { ...process.env, EVENT_STREAM: key, WORKER_CAPACITY: "1" };
  const docker = (...args) =>
    execFileSync("docker", args, {
      cwd: root,
      encoding: "utf8",
      env,
      timeout: 90000,
      stdio: ["ignore", "pipe", "pipe"],
    }).trim();
  const compose = (...args) =>
    docker("compose", "-p", projectName, "--profile", "pool", ...args);
  try {
    assert.equal(
      compose("ps", "-aq", "worker"),
      "",
      "Use a dedicated project without existing workers",
    );
    const orgId = (
      await db.organization.create({ data: { name: "Pool smoke" } })
    ).id;
    env.POSEINTEL_ORG_ID = orgId;
    const camera = await db.camera.create({
      data: { orgId, name: "Replay", source: "north", kind: "FILE" },
    });
    const s = new Scheduler(db, redis, orgId, [camera.id]);
    const consumer = new Consumer(redis, (g, m) => project(db, g, m), {
      key,
      idle: 5000,
      attempts: 5,
      keep: 60000,
      deadLimit: 10,
    });
    await consumer.init();
    started = true;
    compose(
      "up",
      "-d",
      "--no-deps",
      "--no-build",
      "--scale",
      "worker=2",
      "worker",
    );
    const ids = compose("ps", "-q", "worker").split(/\s+/);
    assert.equal(ids.length, 2);
    for (const id of ids) {
      const limits = JSON.parse(
        docker("inspect", "--format", "{{json .HostConfig}}", id),
      );
      assert.equal(limits.Memory, 3 * 1024 ** 3);
      assert.equal(limits.NanoCpus, 2e9);
      assert.equal(limits.PidsLimit, 256);
      assert.equal(limits.ReadonlyRootfs, true);
    }
    console.log("Worker runtime limits verified");
    async function until(label, fn, timeout) {
      const end = Date.now() + timeout;
      while (Date.now() < end) {
        const result = await fn();
        if (result) return result;
        await sleep(350);
      }
      throw Error("Timed out: " + label);
    }
    await until(
      "registration",
      async () => (await s.workers()).length === 2,
      180000,
    );
    console.log("Two workers registered");
    let takeoverAt;
    const sample = async (exclude) => {
      await s.tick();
      for (const group of groups) await consumer.tick(group);
      const [current] = (await s.status()).assignments;
      if (!current.sessionId || current.workerId === exclude) return;
      if (exclude && !takeoverAt) takeoverAt = Date.now();
      const found = await db.behaviorEvent.findFirst({
        where: { orgId, sessionId: current.sessionId },
      });
      if (found) return current;
    };
    const first = await until("first prediction", () => sample(), 45000);
    const owner = ids.find((id) => docker("logs", id).includes(first.workerId));
    assert.ok(owner);
    const crash = process.env.POOL_FAULT === "kill";
    if (!crash) paused = owner;
    const start = Date.now();
    docker(crash ? "kill" : "pause", owner);
    const pauseConfirmed = Date.now();
    const next = await until(
      "failover prediction",
      () => sample(first.workerId),
      45000,
    );
    const recoveryMs = Date.now() - start;
    assert.ok(next.fence > first.fence);
    assert.notEqual(next.sessionId, first.sessionId);
    if (paused) docker("unpause", paused);
    paused = undefined;
    await sleep(1800);
    await s.tick();
    const [after] = (await s.status()).assignments;
    assert.equal(after.sessionId, next.sessionId);
    const events = (await redis.xrange(key, "-", "+")).map(([, v]) =>
      JSON.parse(v[1]),
    );
    const boundary = events.findIndex((e) => e.fence === next.fence);
    assert.ok(boundary >= 0);
    assert.equal(
      events.slice(boundary).filter((e) => e.fence === first.fence).length,
      0,
    );
    assert.equal(await redis.xlen(key + ":dead"), 0);
    console.log(
      JSON.stringify({
        recoveryMs,
        fault: crash ? "kill" : "pause",
        [crash ? "killCommandMs" : "pauseCommandMs"]: pauseConfirmed - start,
        takeoverMs: takeoverAt - start,
        firstFence: first.fence,
        nextFence: next.fence,
        oldOwnerEventsAfterTakeover: 0,
      }),
    );
  } finally {
    try {
      if (paused) docker("unpause", paused);
      if (started) compose("stop", "worker");
    } finally {
      redis.disconnect();
      await db.$disconnect();
    }
  }
}
main().catch((e) => {
  console.error(e.message);
  process.exitCode = 1;
});
