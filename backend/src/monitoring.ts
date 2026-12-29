import { Controller, Get, Param, Query, Injectable, NotFoundException, OnModuleDestroy } from "@nestjs/common";
import { JwtService } from "@nestjs/jwt";
import { spawn, ChildProcessWithoutNullStreams } from "node:child_process";
import { createInterface } from "node:readline";
import { resolve } from "node:path";
import { Prisma } from "@prisma/client";
import { Db } from "./db";
import { Org } from "./auth";

// The bundled ws implementation is MIT licensed. See vendor/ws/LICENSE.
const { WebSocketServer } = require("../vendor/ws");
type Stats = {
  frames: number; detections: number; occluded: number; classified: number;
  confidenceSum: number; fpsSum: number; peakPeople: number;
  counts: Record<string, number>;
  timeline: { second: number; people: number; counts: Record<string, number> }[];
};
const labels = ["attentive", "distracted", "hand_raising", "writing"];
function counts() { return Object.fromEntries(labels.map(k => [k, 0])); }
function empty(): Stats {
  return { frames: 0, detections: 0, occluded: 0, classified: 0, confidenceSum: 0,
    fpsSum: 0, peakPeople: 0, counts: counts(), timeline: [] };
}
type Prediction = { width: number; height: number; fps: number; people: {
  id: number; label: string | null; confidence: number | null; occlusion: string;
}[] };
function add(s: Stats, p: Prediction, elapsed: number) {
  s.frames++; s.detections += p.people.length; s.fpsSum += p.fps;
  s.peakPeople = Math.max(s.peakPeople, p.people.length);
  const second = Math.floor(elapsed / 5000) * 5;
  let bucket = s.timeline[s.timeline.length - 1];
  if (!bucket || bucket.second !== second) {
    bucket = { second, people: 0, counts: counts() }; s.timeline.push(bucket);
  }
  bucket.people += p.people.length;
  for (const person of p.people) {
    if (person.occlusion !== "visible") s.occluded++;
    if (person.label && labels.includes(person.label) && person.confidence !== null) {
      s.classified++; s.confidenceSum += person.confidence;
      s.counts[person.label]++; bucket.counts[person.label]++;
    }
  }
}

@Controller("monitoring")
export class MonitoringController {
  constructor(private db: Db) {}
  @Get("sessions")
  list(@Org() orgId: string, @Query("page") page?: string) {
    const n = Math.max(0, Math.min(10000, Math.floor(Number(page) || 0)));
    return this.db.monitoringSession.findMany({
      where: { orgId }, orderBy: { createdAt: "desc" }, skip: n * 50, take: 50,
    });
  }
  @Get("sessions/:id")
  async get(@Org() orgId: string, @Param("id") id: string) {
    const row = await this.db.monitoringSession.findFirst({ where: { orgId, id } });
    if (!row) throw new NotFoundException();
    return row;
  }
}

@Injectable()
export class Monitoring implements OnModuleDestroy {
  private server: any;
  private active = 0;
  constructor(private db: Db, private jwt: JwtService) {}
  async onModuleInit() {
    // A single API instance owns live sessions in this deployment.
    await this.db.monitoringSession.updateMany({
      where: { status: "LIVE" }, data: { status: "INTERRUPTED", endedAt: new Date() },
    });
  }
  attach(http: import("node:http").Server) {
    this.server = new WebSocketServer({ noServer: true, maxPayload: 3 * 1024 * 1024,
      perMessageDeflate: false });
    http.on("upgrade", (req, socket, head) => {
      if (req.url?.split("?")[0] !== "/live") { socket.destroy(); return; }
      this.server.handleUpgrade(req, socket, head, (ws: any) => this.connection(ws));
    });
  }
  private connection(ws: any) {
    let child: ChildProcessWithoutNullStreams | undefined;
    let session: string | undefined, stats = empty(), started = 0;
    let claimed = false, closed = false, counted = false, busy = false;
    let pending: ((line: string) => void) | undefined;
    let chain = Promise.resolve();
    const send = (value: unknown) => { if (ws.readyState === 1) ws.send(JSON.stringify(value)); };
    const timeout = setTimeout(() => { if (!claimed) ws.close(); }, 10000);
    const save = async (done = false) => {
      if (!session) return;
      await this.db.monitoringSession.update({ where: { id: session }, data: {
        stats: stats as unknown as Prisma.InputJsonValue,
        ...(done ? { status: "COMPLETED", endedAt: new Date() } : {}),
      } });
    };
    const finish = async () => {
      clearTimeout(timeout);
      child?.kill();
      if (counted) { this.active--; counted = false; }
      await save(true).catch(() => {});
    };
    ws.on("close", () => {
      closed = true;
      child?.kill();
      pending?.("");
      chain = chain.then(finish).catch(() => {});
    });
    ws.on("error", () => ws.close());
    ws.on("message", (raw: Buffer) => {
      if (busy) { send({ type: "error", message: "Wait for the previous frame." }); return; }
      busy = true;
      chain = chain.then(async () => {
        const msg = JSON.parse(raw.toString());
        if (!claimed) {
          if (msg.type !== "start" || typeof msg.token !== "string") throw Error("Invalid start");
          const payload = await this.jwt.verifyAsync(msg.token, {
            algorithms: ["HS256"], issuer: "poseintel", audience: "poseintel-api",
          });
          const user = await this.db.user.findUnique({ where: { id: payload.sub } });
          if (!user || user.role !== "ADMIN") throw Error("Monitoring requires an administrator");
          if (this.active >= Number(process.env.MAX_LIVE_SESSIONS || 2)) throw Error("Monitoring capacity reached");
          this.active++; counted = true;
          claimed = true; clearTimeout(timeout);
          const row = await this.db.monitoringSession.create({ data: {
            orgId: user.orgId, name: String(msg.name || "Classroom session").slice(0, 100),
            source: msg.source === "webcam" ? "webcam" : "video",
            stats: stats as unknown as Prisma.InputJsonValue,
          } });
          session = row.id; started = Date.now();
          if (closed) return;
          child = spawn(process.env.PYTHON || "python", ["-B", "live_worker.py"], {
            cwd: process.env.MODEL_DIR || resolve("../Posture Detection"),
            stdio: "pipe", windowsHide: true,
          });
          child.stderr.resume();
          const lines = createInterface({ input: child.stdout });
          lines.on("line", line => { if (pending) { const cb = pending; pending = undefined; cb(line); } });
          child.on("error", () => { send({ type: "error", message: "Could not start model worker." }); ws.close(); });
          child.on("exit", () => { if (!closed) { send({ type: "error", message: "Model worker stopped." }); ws.close(); } });
          child.stdin.on("error", () => ws.close());
          send({ type: "ready", id: session }); return;
        }
        if (msg.type === "stop") { await save(true); send({ type: "done" }); ws.close(); return; }
        if (msg.type !== "frame" || typeof msg.image !== "string" ||
            msg.image.length > 2800000 || !/^[A-Za-z0-9+/]+={0,2}$/.test(msg.image)) throw Error("Invalid frame");
        if (Date.now() - started > 3600000) throw Error("Session limit reached");
        const output = await new Promise<string>((resolveLine, reject) => {
          const timer = setTimeout(() => { pending = undefined; reject(Error("Model timed out")); }, 120000);
          pending = line => { clearTimeout(timer); resolveLine(line); };
          child!.stdin.write(JSON.stringify({ image: msg.image }) + "\n");
        });
        const prediction = JSON.parse(output);
        if (prediction.error) throw Error("Frame could not be processed");
        add(stats, prediction, Date.now() - started);
        if (stats.frames === 1 || stats.frames % 10 === 0) await save();
        send({ type: "prediction", ...prediction, stats });
      }).catch((e: Error) => {
        send({ type: "error", message: e.message || "Monitoring failed" }); ws.close();
      }).finally(() => { busy = false; });
    });
  }
  onModuleDestroy() { this.server?.clients.forEach((ws: any) => ws.close()); this.server?.close(); }
}
