import {
  Circuit,
  OpenCircuit,
  unavailable,
  redisOptions,
  secret,
} from "./resilience";
import {
  enabled,
  start,
  operation,
  log,
  projection,
  retries,
  sampleStream,
  shutdown,
} from "./telemetry";
import Redis from "ioredis";
import { randomUUID } from "node:crypto";
import { setTimeout as sleep } from "node:timers/promises";
import { Db } from "./db";
import { groups, Group, project, schema, Message } from "./projection";

type Entry = [string, string[]];
type Handler = (group: Group, body: Message) => Promise<void>;

function numberSetting(key: string, fallback: number) {
  const value = Number(process.env[key] ?? fallback);
  if (!Number.isSafeInteger(value) || value < 1) throw Error("Invalid " + key);
  return value;
}
export function settings() {
  return {
    key: process.env.EVENT_STREAM || "poseintel:v1",
    idle: numberSetting("CLAIM_MS", 30000),
    attempts: numberSetting("MAX_DELIVERIES", 5),
    keep: numberSetting("RETENTION_MS", 86400000),
    deadLimit: numberSetting("DLQ_LIMIT", 10000),
  };
}

// A previous owner cannot acknowledge or quarantine a delivery after XAUTOCLAIM.
const finish = `
local p=redis.call('XPENDING',KEYS[1],ARGV[1],ARGV[2],ARGV[2],1)
if #p==0 or p[1][2]~=ARGV[3] then return 0 end
if ARGV[4]~='' then
 if p[1][4]<tonumber(ARGV[5]) then return 0 end
 redis.call('XADD',KEYS[2],'MAXLEN',ARGV[6],'*','sourceId',ARGV[2],'group',ARGV[1],
 'attempts',p[1][4],'reason',ARGV[4],'body',ARGV[7])
end
return redis.call('XACK',KEYS[1],ARGV[1],ARGV[2])
`;

// Never trim past an unread or pending ID. Compare milliseconds conservatively.
const trim = `
local meta=redis.call('XINFO','GROUPS',KEYS[1])
local floor=tonumber(ARGV[1])
local seen={}
for _,row in ipairs(meta) do
 local g={}
 for i=1,#row,2 do g[row[i]]=row[i+1] end
 seen[g.name]=true
 local id=g['last-delivered-id']
 if g.pending>0 then id=redis.call('XPENDING',KEYS[1],g.name)[2] end
 floor=math.min(floor,tonumber(string.match(id,'^%d+')))
end
for i=2,#ARGV do if not seen[ARGV[i]] then return 0 end end
return redis.call('XTRIM',KEYS[1],'MINID',string.format('%.0f-0',math.max(floor,0)))
`;

export class Consumer {
  readonly name = randomUUID();
  private cursors = new Map<Group, string>();
  constructor(
    readonly redis: Redis,
    readonly handle: Handler,
    readonly config = settings(),
  ) {}
  async init() {
    for (const group of groups) {
      try {
        await this.redis.xgroup(
          "CREATE",
          this.config.key,
          group,
          "0",
          "MKSTREAM",
        );
      } catch (err) {
        if (!(err instanceof Error && err.message.startsWith("BUSYGROUP")))
          throw err;
      }
    }
  }
  async trim() {
    return this.redis.eval(
      trim,
      1,
      this.config.key,
      Date.now() - this.config.keep,
      ...groups,
    );
  }
  async process(group: Group, [id, fields]: Entry) {
    let reason = "invalid_envelope";
    try {
      if (fields.length !== 2 || fields[0] !== "body") throw Error();
      const body = schema.parse(JSON.parse(fields[1]));
      reason = "projection_failed";
      const timer = projection.startTimer({ group });
      try {
        await operation(
          "project." + group,
          async () => {
            await this.handle(group, body);
            if (enabled && body.traceparent)
              log("projected", { group, type: body.type });
          },
          body.traceparent,
        );
        timer({ result: "ok" });
      } catch (e) {
        timer({ result: "error" });
        throw e;
      }
      reason = "";
    } catch (e) {
      if (unavailable(e) || e instanceof OpenCircuit) throw e;
      log("delivery_failed", { group, reason });
    }
    const { key, attempts, deadLimit } = this.config;
    await this.redis.eval(
      finish,
      2,
      key,
      key + ":dead",
      group,
      id,
      this.name,
      reason,
      attempts,
      deadLimit,
      fields.length === 2 && fields[0] === "body"
        ? fields[1]
        : JSON.stringify(fields),
    );
  }
  async tick(group: Group) {
    const { key, idle } = this.config;
    const [next, old] = (await this.redis.xautoclaim(
      key,
      group,
      this.name,
      idle,
      this.cursors.get(group) ?? "0-0",
      "COUNT",
      16,
    )) as [string, Entry[]];
    this.cursors.set(group, next);
    if (old.length) retries.labels("reclaim").inc(old.length);
    for (const entry of old) await this.process(group, entry);
    const fresh = (await this.redis.xreadgroup(
      "GROUP",
      group,
      this.name,
      "COUNT",
      16,
      "STREAMS",
      key,
      ">",
    )) as [string, Entry[]][] | null;
    for (const entry of fresh?.[0][1] ?? []) await this.process(group, entry);
    return old.length + (fresh?.[0][1].length ?? 0);
  }
}

export async function run(signal?: AbortSignal) {
  const url = secret("REDIS_URL");
  if (!url) throw Error("Set REDIS_URL");
  start("consumer", 9465);
  const config = settings();
  const db = new Db();
  const client = new Redis(url, redisOptions);
  client.on("error", () => log("redis_unavailable"));
  const circuit = new Circuit();
  const consumer = new Consumer(
    client,
    (group, body) => circuit.run(() => project(db, group, body), unavailable),
    config,
  );
  let sampling = false;
  const monitor = enabled
    ? setInterval(() => {
        if (!sampling && ready) {
          sampling = true;
          sampleStream(client, config.key)
            .catch(() => log("stream_sample_failed"))
            .finally(() => {
              sampling = false;
            });
        }
      }, 5000)
    : undefined;
  let stopping = false,
    ready = false,
    nextTrim = 0;
  const stop = () => {
    stopping = true;
  };
  process.once("SIGINT", stop);
  process.once("SIGTERM", stop);
  try {
    while (!stopping && !signal?.aborted) {
      try {
        if (!ready) {
          await consumer.init();
          ready = true;
        }
        let count = 0;
        for (const group of groups) count += await consumer.tick(group);
        if (Date.now() >= nextTrim) {
          await consumer.trim();
          nextTrim = Date.now() + 30000;
        }
        if (!count) await sleep(150);
      } catch {
        ready = false;
        retries.labels("consumer").inc();
        log("stream_unavailable");
        await sleep(500 + Math.random() * 1000);
      }
    }
  } finally {
    process.off("SIGINT", stop);
    process.off("SIGTERM", stop);
    clearInterval(monitor);
    client.disconnect();
    await shutdown();
    await db.$disconnect();
  }
}
if (require.main === module)
  run().catch(() => {
    log("consumer_start_failed");
    process.exitCode = 1;
  });
