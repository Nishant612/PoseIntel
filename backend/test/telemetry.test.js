const { schema } = require("../dist/projection");
const { sampleStream, registry } = require("../dist/telemetry");
const { randomUUID } = require("node:crypto");
test("trace context is optional and restricted to a fixed envelope", () => {
  const body = {
    id: randomUUID(),
    orgId: randomUUID(),
    workerId: randomUUID(),
    at: new Date().toISOString(),
    type: "worker",
    state: "online",
    v: 1,
  };
  expect(schema.parse(body)).toEqual(body);
  const traceparent = "00-" + "a".repeat(32) + "-" + "b".repeat(16) + "-03";
  expect(schema.parse({ ...body, traceparent }).traceparent).toBe(traceparent);
  expect(() => schema.parse({ ...body, traceparent: "private" })).toThrow();
});
test("stream gauges exclude foreign group names and preserve unknown lag", async () => {
  const redis = {
    xinfo: async () => [
      ["name", "private-value", "pending", 9],
      ["name", "alerts", "pending", 4, "lag", null],
      ["name", "analytics", "pending", 1, "lag", 7],
    ],
    xlen: async () => 3,
  };
  await sampleStream(redis, "test");
  const metrics = await registry.metrics();
  expect(metrics).toContain('pose_stream_pending{group="alerts"} 4');
  expect(metrics).not.toContain('pose_stream_lag{group="alerts"}');
  expect(metrics).toContain('pose_stream_lag{group="analytics"} 7');
  expect(metrics).toContain("pose_dead_letters 3");
  expect(metrics).not.toContain("private-value");
});
