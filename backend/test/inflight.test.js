const { InFlight } = require("../dist/inflight");
const { CameraController } = require("../dist/resources");

test("reads share only in-flight work and retry after failure", async () => {
  const reads = new InFlight();
  const load = jest
    .fn()
    .mockRejectedValueOnce(new Error("offline"))
    .mockResolvedValue(2);
  const first = reads.read("u", load);
  expect(reads.read("u", load)).toBe(first);
  await expect(first).rejects.toThrow("offline");
  expect(await reads.read("u", load)).toBe(2);
  expect(await reads.read("u", load)).toBe(2);
  expect(load).toHaveBeenCalledTimes(3);
});

test("camera reads partition tenants, pages, search and kinds", async () => {
  const findMany = jest.fn(async (q) => [q.where.orgId]);
  const c = new CameraController({ camera: { findMany } });
  const query = { page: 1, limit: 10 };
  const results = await Promise.all([
    c.list("A", query),
    c.list("A", { ...query }),
    c.list("B", query),
    c.list("A", { ...query, page: 2 }),
    c.list("A", { ...query, q: "east" }),
    c.list("A", { ...query, kind: "FILE" }),
    c.list("A", { ...query, limit: 5 }),
  ]);
  expect(results[2]).toEqual(["B"]);
  expect(findMany).toHaveBeenCalledTimes(6);
});

test.each(["create", "replace", "remove"])(
  "%s detaches earlier camera reads",
  async (method) => {
    let finish;
    const write = jest.fn(async () => ({}));
    const findMany = jest
      .fn()
      .mockImplementationOnce(
        () =>
          new Promise((r) => {
            finish = r;
          }),
      )
      .mockResolvedValue(["new"]);
    const c = new CameraController({
      camera: { findMany, create: write, update: write, delete: write },
    });
    const old = c.list("A", { page: 1, limit: 10 });
    await c[method]("A", "id", { name: "lab", source: "north", kind: "FILE" });
    const latest = c.list("A", { page: 1, limit: 10 });
    finish(["old"]);
    expect(await old).toEqual(["old"]);
    expect(await latest).toEqual(["new"]);
  },
);
