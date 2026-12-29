const assert = require("node:assert/strict");
const { spawn, execFileSync } = require("node:child_process");
const { randomUUID } = require("node:crypto");
const { setTimeout: sleep } = require("node:timers/promises");
const { createApp } = require("../dist/main");
const { Db } = require("../dist/db");
const { flush } = require("../dist/telemetry");
const Redis = require("ioredis");
const request = require("supertest");
const root = require("node:path").resolve(__dirname, "../..");
const children = [];
const logs = [];
function launch(command, args, cwd = process.cwd()) {
  const child = spawn(command, args, {
    cwd,
    windowsHide: true,
    stdio: ["ignore", "pipe", "inherit"],
  });
  children.push(child);
  child.stdout.on("data", (data) => {
    logs.push(data.toString());
    if (logs.length > 3000) logs.shift();
  });
  child.on("exit", (code) => {
    if (code) console.error("Exit", command, code);
  });
}
async function until(label, fn, seconds = 60) {
  const end = Date.now() + seconds * 1000;
  while (Date.now() < end) {
    const result = await fn();
    if (result) return result;
    await sleep(500);
  }
  throw Error("Timeout " + label);
}
async function read(url, headers = {}) {
  const r = await fetch(url, { headers, signal: AbortSignal.timeout(5000) });
  if (!r.ok) throw Error("HTTP " + r.status + " " + url.split("?")[0]);
  return r.json();
}
async function prom(expr) {
  const result = await read(
    "http://127.0.0.1:9090/api/v1/query?query=" + encodeURIComponent(expr),
  );
  return result.data.result.map((x) => Number(x.value[1]));
}
async function main() {
  const env = process.env;
  assert.match(env.COMPOSE_PROJECT_NAME, /^sqobs[a-f0-9]{12}$/);
  assert.equal(
    new URL(env.DATABASE_URL).searchParams.get("schema"),
    "phase8_test",
  );
  for (const k of ["DATABASE_URL", "REDIS_URL"])
    assert.equal(new URL(env[k]).hostname, "127.0.0.1");
  const docker = (...args) =>
    execFileSync("docker", args, {
      cwd: root,
      encoding: "utf8",
      timeout: 90000,
      stdio: ["ignore", "pipe", "pipe"],
    }).trim();
  const compose = (...args) => docker("compose", "--profile", "pool", ...args);
  const app = await createApp();
  await app.init();
  const db = app.get(Db),
    redis = new Redis(env.REDIS_URL);
  const http = request(app.getHttpServer());
  let paused, timer;
  try {
    const response = await http
      .post("/v1/auth/register")
      .send({
        email: randomUUID() + "@example.org",
        password: randomUUID(),
        organization: "Telemetry",
      })
      .expect(201);
    const token = response.body.accessToken;
    const traceId = response.headers["x-trace-id"];
    assert.match(traceId, /^[0-9a-f]{32}$/);
    const poll = () =>
      http
        .get("/v1/organization")
        .set("Authorization", "Bearer " + token)
        .expect(200);
    const orgId = (await poll()).body.id;
    const camera = await db.camera.create({
      data: { orgId, name: "Sample", kind: "FILE", source: "north" },
    });
    env.POSEINTEL_ORG_ID = orgId;
    env.POSEINTEL_CAMERA_IDS = camera.id;
    launch(process.execPath, ["dist/consumer.js"]);
    launch(process.execPath, ["dist/scheduler.js"]);
    launch(
      "python",
      [
        "-B",
        "-m",
        "uvicorn",
        "service:app",
        "--host",
        "127.0.0.1",
        "--port",
        "18008",
        "--no-access-log",
      ],
      root + "/Posture Detection",
    );
    timer = setInterval(
      () =>
        poll()
          .then(() => {})
          .catch(() => {}),
      1100,
    );
    await redis.xadd(env.EVENT_STREAM, "*", "body", "invalid");
    compose(
      "up",
      "-d",
      "--no-build",
      "--no-deps",
      "--scale",
      "worker=2",
      "worker",
    );
    const ids = compose("ps", "-q", "worker").split(/\s+/);
    assert.equal(ids.length, 2);
    const headers = {
      Authorization:
        "Basic " +
        Buffer.from("admin:" + env.GRAFANA_PASSWORD).toString("base64"),
    };
    const grafana = (path) =>
      read("http://127.0.0.1:3100/api/" + path, headers);
    let panels = 0,
      queries = 0;
    for (const uid of ["pose-services", "pose-pipeline"]) {
      const { dashboard } = await grafana("dashboards/uid/" + uid);
      for (const p of dashboard.panels) {
        panels++;
        for (const target of p.targets) {
          await prom(target.expr);
          queries++;
        }
      }
    }
    console.log("Grafana panels", panels, "PromQL checks", queries);
    await flush();
    const traces = (id) => read("http://127.0.0.1:16686/api/traces/" + id);
    assert.equal((await traces(traceId)).data[0].traceID, traceId);
    console.log("API trace found");
    // Keep a failure visible for at least two scrapes for rate queries.
    await http.get("/v1/organization").expect(401);
    const sample = async (old) =>
      db.behaviorEvent.findFirst({
        where: { orgId, ...(old ? { sessionId: { not: old } } : {}) },
        include: { session: true },
      });
    const first = await until("first stored prediction", () => sample(), 180);
    const owner = ids.find((id) =>
      docker("logs", id).includes(first.session.workerId),
    );
    assert(owner);
    paused = owner;
    const started = Date.now();
    docker("pause", owner);
    const next = await until(
      "worker takeover",
      () => sample(first.sessionId),
      60,
    );
    console.log("Time to replacement prediction ms", Date.now() - started);
    docker("unpause", owner);
    paused = null;
    const item = await db.streamMessage.findUniqueOrThrow({
      where: { id: next.id },
    });
    const tid = item.payload.traceparent.split("-")[1];
    await sleep(2500);
    const t = (await traces(tid)).data[0];
    const ops = t.spans.map((s) => s.operationName);
    console.log("Correlated spans", ops);
    assert(
      ops.includes("frame.predict") &&
        ops.includes("frame.publish") &&
        ops.includes("project.storage"),
    );
    const startUs = t.spans.find(
      (span) => span.operationName === "frame.predict",
    ).startTime;
    const stored = t.spans.filter(
      (span) => span.operationName === "project.storage",
    );
    const elapsedMs =
      (Math.max(...stored.map((span) => span.startTime + span.duration)) -
        startUs) /
      1000;
    assert(Number.isFinite(elapsedMs) && elapsedMs >= 0);
    console.log("Prediction start to last traced storage span ms", elapsedMs);
    assert(logs.join("").includes(tid));
    const apiProbe = await fetch("http://127.0.0.1:18008/v1/publisher", {
      headers: { traceparent: "00-" + traceId + "-1234567890abcdef-01" },
    });
    assert.equal(apiProbe.status, 401);
    assert.equal(apiProbe.headers.get("x-trace-id"), traceId);
    const check = await read("http://127.0.0.1:18008/ready");
    assert.equal(check.status, "ready");
    await http.get("/v1/organization").expect(401);
    await sleep(10000);
    assert(
      (await traces(traceId)).data[0].spans.some(
        (s) => s.operationName === "HTTP /v1/publisher",
      ),
    );
    console.log("FastAPI W3C trace propagation verified");
    const targets = (await read("http://127.0.0.1:9090/api/v1/targets")).data
      .activeTargets;
    console.log(
      "Targets",
      targets.map((t) => [t.labels.job, t.health, t.lastError]),
    );
    assert.equal(targets.filter((t) => t.health === "up").length, 6);
    const result = await grafana(
      "datasources/proxy/uid/pose-prom/api/v1/query?query=up",
    );
    assert.equal(result.data.result.length, 6);
    assert(
      (
        await grafana("datasources/proxy/uid/pose-traces/api/services")
      ).data.includes("pose-worker"),
    );
    for (const metric of [
      "pose_http_seconds_count",
      "pose_query_seconds_count",
      "pose_frame_seconds_count",
      "pose_queue_depth",
      "pose_stream_lag",
      "pose_stream_pending",
      "pose_retries_total",
      "pose_worker_reassignment_seconds_count",
      "pose_rss_bytes",
      "pose_cpu_seconds",
      'pose_http_seconds_count{status="401"}',
      "pose_dead_letters",
    ]) {
      const values = await prom("sum(" + metric + ")");
      console.log(metric, values);
      assert(values.length && Number.isFinite(values[0]));
      if (
        ![
          "pose_stream_lag",
          "pose_stream_pending",
          "pose_queue_depth",
        ].includes(metric)
      )
        assert(values[0] > 0);
    }
    console.log(
      "Observed frame drop counters",
      await prom("sum(pose_frame_drops_total)"),
    );
    for (const q of [0.5, 0.95, 0.99]) {
      const [value] = await prom(
        "histogram_quantile(" +
          q +
          ', sum by(le)(rate(pose_http_seconds_bucket{job="api"}[2m])))',
      );
      assert(Number.isFinite(value));
      console.log("API synthetic percentile", q, value, "seconds");
    }
  } finally {
    clearInterval(timer);
    for (const child of children) child.kill();
    redis.disconnect();
    await app.close();
    if (paused) docker("unpause", paused);
  }
}
main().catch((e) => {
  console.error(e.message, e.stack?.split("\n").slice(1, 4));
  process.exitCode = 1;
});
