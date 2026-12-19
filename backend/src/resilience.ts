import { log } from "./telemetry";
import { trace } from "@opentelemetry/api";
import { readFileSync } from "node:fs";
import { Prisma } from "@prisma/client";
import type { Request, Response, NextFunction } from "express";
import type { Db } from "./db";

export function secret(name: string) {
  const file = process.env[name + "_FILE"];
  return file ? readFileSync(file, "utf8").trim() : process.env[name];
}

export function unavailable(e: unknown) {
  return (
    e instanceof Prisma.PrismaClientInitializationError ||
    (e instanceof Prisma.PrismaClientKnownRequestError &&
      ["P1001", "P1002", "P1008", "P1017", "P2024", "P2028", "P2034"].includes(
        e.code,
      ))
  );
}
export const redisOptions = {
  connectTimeout: 2000,
  commandTimeout: 3000,
  maxRetriesPerRequest: 1,
  retryStrategy: (n: number) =>
    Math.round(
      (0.5 + Math.random() / 2) * Math.min(5000, 100 * 2 ** Math.min(n, 6)),
    ),
};
export class Circuit {
  private failures = 0;
  private until = 0;
  private probing = false;
  async run<T>(
    fn: () => Promise<T>,
    retryable: (e: unknown) => boolean = () => true,
  ): Promise<T> {
    if (this.probing || Date.now() < this.until) throw new OpenCircuit();
    const probe = this.until !== 0;
    if (probe) this.probing = true;
    try {
      const value = await fn();
      if (probe || !this.until) {
        this.failures = 0;
        this.until = 0;
      }
      return value;
    } catch (e) {
      if (retryable(e)) {
        if (++this.failures >= 3) this.until = Date.now() + 5000;
      } else if (probe) {
        this.until = this.failures = 0;
      }
      throw e;
    } finally {
      if (probe) this.probing = false;
    }
  }
}
export class OpenCircuit extends Error {}

export function controls(db: Db) {
  let start = Date.now(),
    auth = 0,
    requests = 0;
  const check = new Circuit();
  return async (
    req: Request & { user?: { id: string; orgId: string } },
    res: Response,
    next: NextFunction,
  ) => {
    res.set({
      "Cache-Control": "no-store",
      "X-Content-Type-Options": "nosniff",
      "Referrer-Policy": "no-referrer",
    });
    const path = req.path.toLowerCase().replace(/\/+$/, "");
    if (path === "/health/live") return res.json({ status: "ok" });
    if (path === "/health/ready") {
      try {
        await check.run(async () => await db.$queryRaw`SELECT 1`);
        return res.json({ status: "ready" });
      } catch {
        return res.status(503).json({ status: "unavailable" });
      }
    }
    if (!path.startsWith("/v1/")) return next();
    const login = path.startsWith("/v1/auth/");
    const active = trace.getActiveSpan();
    res.once("finish", () => {
      if (req.method !== "GET" || res.statusCode >= 400)
        log(
          "audit",
          {
            method: req.method,
            route: req.route?.path ?? "unmatched",
            actor: req.user?.id,
            org: req.user?.orgId,
            status: res.statusCode,
          },
          active,
        );
    });
    if (Date.now() - start >= 60000) {
      start = Date.now();
      auth = requests = 0;
    }
    if (++requests > 600 || (login && ++auth > 20)) {
      res.set(
        "Retry-After",
        String(Math.max(1, Math.ceil((start + 60000 - Date.now()) / 1000))),
      );
      return res
        .status(429)
        .json({ statusCode: 429, message: "Rate limit reached" });
    }
    next();
  };
}
