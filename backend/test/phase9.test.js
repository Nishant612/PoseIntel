const { EventEmitter } = require("node:events");
process.env.POSEINTEL_OBSERVE = "1";
const { requestTrace, http, operation } = require("../dist/telemetry");

test("aborted requests count once without exposing user-controlled paths", async () => {
  const res = Object.assign(new EventEmitter(), { setHeader: jest.fn(), writableFinished: false });
  const next = jest.fn();
  requestTrace({ headers: {}, path: "/cameras/private-id" }, res, next);
  expect(next).toHaveBeenCalledTimes(1);
  res.emit("close");
  res.emit("finish");
  const { values } = await http.get();
  const counts = values.filter(v => v.metricName.endsWith("_count"));
  expect(counts).toHaveLength(1);
  expect(counts[0]).toMatchObject({ labels: { route: "unmatched", status: "499" }, value: 1 });
});

test("traced operations preserve result and original failure", async () => {
  expect(await operation("read", async () => 7)).toBe(7);
  const failure = new Error("storage offline");
  await expect(operation("write", async () => { throw failure; })).rejects.toBe(failure);
});
