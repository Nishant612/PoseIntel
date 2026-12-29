const { GenericContainer, Wait } = require("testcontainers");
const { randomBytes } = require("node:crypto");
const { spawn } = require("node:child_process");
const fs = require("node:fs");
const request = require("supertest");
const secret = () => randomBytes(24).toString("hex");
const output =
  process.env.POSEINTEL_RESULTS ||
  (process.argv.includes("--test-only")
    ? "../.phase10/coverage/"
    : "../docs/phase9/");
fs.mkdirSync(output, { recursive: true });
function run(command, args, options = {}) {
  return new Promise((resolve, reject) => {
    const child = spawn(command, args, { stdio: "inherit", ...options });
    child.on("error", reject);
    child.on("close", (code) =>
      code === 0 ? resolve() : reject(Error(command + " exit " + code)),
    );
  });
}
async function main() {
  const pg = secret(),
    redis = secret();
  const containers = [];
  let app;
  try {
    const db = await new GenericContainer("postgres:16-alpine")
      .withEnvironment({ POSTGRES_PASSWORD: pg })
      .withExposedPorts(5432)
      .withWaitStrategy(Wait.forLogMessage(/ready to accept connections/, 2))
      .start();
    containers.push(db);
    const cache = await new GenericContainer("redis:7.4-alpine")
      .withCommand(["redis-server", "--requirepass", redis])
      .withExposedPorts(6379)
      .start();
    containers.push(cache);
    for (const key of [
      "DATABASE_URL_FILE",
      "REDIS_URL_FILE",
      "JWT_SECRET_FILE",
    ])
      delete process.env[key];
    Object.assign(process.env, {
      DATABASE_URL:
        "postgresql://postgres:" +
        pg +
        "@127.0.0.1:" +
        db.getMappedPort(5432) +
        "/postgres?schema=phase2_test",
      REDIS_URL:
        "redis://:" + redis + "@127.0.0.1:" + cache.getMappedPort(6379) + "/0",
      JWT_SECRET: secret(),
      POSEINTEL_TEST_REDIS: "1",
    });
    await run(process.execPath, [
      "node_modules/prisma/build/index.js",
      "migrate",
      "deploy",
    ]);
    if (!process.argv.includes("--load-only")) {
      await run("python", ["-B", "-m", "pytest", "-q", "--disable-warnings"], {
        cwd: "../Posture Detection",
      });
      await run(process.execPath, [
        "node_modules/jest/bin/jest.js",
        "--runInBand",
        "--silent",
        "--coverage",
        "--coverageReporters=text",
        "--coverageReporters=json-summary",
        "--coverageDirectory=" + output,
      ]);
    }
    if (process.argv.includes("--test-only")) return;
    app = await require("../dist/main").createApp();
    await app.listen(0, "127.0.0.1");
    const server = app.getHttpServer();
    server.maxConnections = 128;
    const client = request(server);
    const { body } = await client
      .post("/v1/auth/register")
      .send({
        email: secret() + "@example.org",
        password: secret(),
        organization: "Benchmark",
      })
      .expect(201);
    await client
      .post("/v1/cameras")
      .set("Authorization", "Bearer " + body.accessToken)
      .send({ name: "Lab", kind: "RTSP", source: "lab-1" })
      .expect(201);
    const fd = fs.openSync(require("node:path").join(output, "k6.json"), "w");
    try {
      await run(
        "docker",
        [
          "run",
          "--rm",
          "-i",
          "-e",
          "TOKEN",
          "-e",
          "PORT",
          "grafana/k6:1.2.3",
          "run",
          "--quiet",
          "-",
        ],
        {
          env: {
            ...process.env,
            TOKEN: body.accessToken,
            PORT: String(server.address().port),
          },
          stdio: [fs.openSync("test/load.k6.js", "r"), fd, "inherit"],
        },
      );
    } finally {
      fs.closeSync(fd);
    }
  } finally {
    try {
      await app?.close();
    } finally {
      await Promise.all(containers.map((c) => c.stop()));
    }
  }
}
main().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
