const { randomUUID } = require("node:crypto");
const Redis = require("ioredis");
const { Consumer, run } = require("../dist/consumer");
const { Scheduler, main } = require("../dist/scheduler");
const { groups } = require("../dist/projection");

const suite =
  process.env.POSEINTEL_TEST_REDIS === "1" ? describe : describe.skip;
suite("Service lifecycle on isolated Redis and PostgreSQL", () => {
  beforeAll(() => {
    expect(new URL(process.env.DATABASE_URL).searchParams.get("schema")).toBe(
      "phase2_test",
    );
    process.env.POSEINTEL_ORG_ID = randomUUID();
    process.env.POSEINTEL_CAMERA_IDS = randomUUID();
    process.env.EVENT_STREAM = "lifecycle:" + randomUUID();
  });
  afterEach(() => jest.restoreAllMocks());
  test.each([
    ["consumer", Consumer, run],
    ["scheduler", Scheduler, main],
  ])(
    "%s retries one failed tick, completes another, and releases signal handlers",
    async (name, Type, start) => {
      const initial = ["SIGINT", "SIGTERM"].map((s) =>
        process.listenerCount(s),
      );
      const controller = new AbortController();
      const timeout = setTimeout(() => controller.abort(), 10000);
      const tick = Type.prototype.tick;
      const spy = jest
        .spyOn(Type.prototype, "tick")
        .mockRejectedValueOnce(new Error("transient"))
        .mockImplementation(async function (...args) {
          const result = await tick.apply(this, args);
          controller.abort();
          return result;
        });
      try {
        await start(controller.signal);
        expect(controller.signal.aborted).toBe(true);
        expect(spy).toHaveBeenCalledTimes(
          name === "consumer" ? groups.length + 1 : 2,
        );
        await expect(spy.mock.results.at(-1).value).resolves.not.toBeNull();
        expect(
          ["SIGINT", "SIGTERM"].map((s) => process.listenerCount(s)),
        ).toEqual(initial);
        if (name === "consumer") {
          const redis = new Redis(process.env.REDIS_URL);
          try {
            const info = await redis.xinfo("GROUPS", process.env.EVENT_STREAM);
            expect(info.map((row) => row[1]).sort()).toEqual(
              [...groups].sort(),
            );
          } finally {
            await redis.del(process.env.EVENT_STREAM);
            redis.disconnect();
          }
        }
      } finally {
        clearTimeout(timeout);
      }
    },
    20000,
  );
});
