import { secret } from "./resilience";
import { Injectable, OnModuleDestroy } from "@nestjs/common";
import { queries, enabled } from "./telemetry";
import { Prisma, PrismaClient } from "@prisma/client";

@Injectable()
export class Db
  extends PrismaClient<Prisma.PrismaClientOptions, "query">
  implements OnModuleDestroy
{
  constructor() {
    let url: URL;
    try {
      url = new URL(secret("DATABASE_URL") ?? "");
      if (!["postgres:", "postgresql:"].includes(url.protocol))
        throw new Error();
    } catch {
      throw new Error("Invalid database configuration");
    }
    url.searchParams.set("connection_limit", "5");
    url.searchParams.set("pool_timeout", "5");
    url.searchParams.set("connect_timeout", "3");
    url.searchParams.set("socket_timeout", "5");
    super({
      datasourceUrl: url.toString(),
      log: enabled ? [{ level: "query", emit: "event" }] : [],
    });
    if (enabled) this.$on("query", (e) => queries.observe(e.duration / 1000));
  }
  async onModuleDestroy() {
    await this.$disconnect();
  }
}

export const safeUser = {
  id: true,
  email: true,
  role: true,
  orgId: true,
  createdAt: true,
} as const;
