import { analyze } from "./analyze";
import {
  ConflictException,
  Injectable,
  NotFoundException,
} from "@nestjs/common";
import { Video } from "@prisma/client";
import { Db } from "../db";
import { log } from "../telemetry";
import { history } from "./config";
import { Storage } from "./storage";
import { Corrupt, verifiedStream } from "./integrity";

@Injectable()
export class Jobs {
  constructor(
    private db: Db,
    private storage: Storage,
  ) {}
  async onModuleInit() {
    if (!process.env.S3_BUCKET && !process.env.MONGODB_URI) return;
    // This deployment has exactly one API instance. Never silently replay interrupted work.
    const interrupted = "Server restarted. Retry manually.";
    const rows = await this.db.video.findMany({
      where: {
        OR: [
          { status: { in: ["STARTING", "COMPLETING", "VERIFYING"] } },
          { job: "PROCESSING" },
        ],
      },
    });
    for (const v of rows)
      await this.db.video.update({
        where: { id: v.id },
        data: {
          ...(v.job === "PROCESSING"
            ? { job: "FAILED" }
            : { status: "FAILED" }),
          error: interrupted,
          history: history(interrupted),
        },
      });
  }
  verify(v: Video) {
    void this.check(v).catch(() =>
      log("Could not persist verification. Check database and restart.", {
        id: v.id,
      }),
    );
  }
  private running = false;
  async start(orgId: string, id: string, upgrade = false) {
    const v = await this.db.video.findFirst({ where: { orgId, id } });
    if (!v) throw new NotFoundException("Video not found");
    if (
      upgrade &&
      (!v.results || typeof v.results !== "object" || "timeline" in v.results)
    )
      throw new ConflictException(
        "Only older summaries need playback analysis.",
      );
    if (this.running)
      throw new ConflictException("Another analysis is running. Retry later.");
    this.running = true;
    try {
      const message = "Processing started";
      await this.db.$transaction(async (tx) => {
        const claim = await tx.video.updateMany({
          where: {
            id,
            orgId,
            status: "READY",
            job: upgrade ? "DONE" : { in: ["IDLE", "FAILED"] },
            updatedAt: v.updatedAt,
          },
          data: { job: "PROCESSING", error: null },
        });
        if (!claim.count)
          throw new ConflictException(
            "Only verified, unprocessed videos can be analyzed.",
          );
        await tx.activityLog.create({ data: { videoId: id, message } });
      });
      log(message, { id });
    } catch (e) {
      this.running = false;
      throw e;
    }
    void this.processVideo(v)
      .catch(() =>
        log(
          "Could not persist processing status. Check database and restart.",
          { id },
        ),
      )
      .finally(() => {
        this.running = false;
      });
    return { id, job: "PROCESSING" };
  }
  private async processVideo(v: Video) {
    const id = v.id;
    try {
      const results = await analyze(this.storage, v);
      const message = "Processing completed";
      await this.db.video.update({
        where: { id },
        data: { results, job: "DONE", history: history(message) },
      });
      log(message, { id });
    } catch (e) {
      const corrupt = e instanceof Corrupt;
      const message = corrupt
        ? "Integrity failed during download. Retry upload."
        : "Processing failed. Check storage, MP4 codec, model files, disk and memory.";
      log(message, { id });
      await this.db.video.update({
        where: { id },
        data: {
          job: "FAILED",
          status: corrupt ? "INTEGRITY_FAILED" : "READY",
          error: message,
          history: history(message),
        },
      });
    }
  }
  private async check(v: Video) {
    try {
      await verifiedStream(this.storage, v);
      const message = "Checksum verified";
      await this.db.$transaction(async (tx) => {
        await tx.video.update({
          where: { id: v.id },
          data: { status: "READY", error: null, history: history(message) },
        });
        if (v.deviceId)
          await tx.device.update({
            where: { id: v.deviceId },
            data: { lastActivity: new Date() },
          });
      });
      log(message, { id: v.id });
    } catch (e) {
      const corrupt = e instanceof Corrupt;
      const message = corrupt
        ? "Integrity check failed. Check the MP4 and retry."
        : "Verification interrupted. Retry from the library.";
      log(message, { id: v.id });
      await this.db.video.update({
        where: { id: v.id },
        data: {
          status: corrupt ? "INTEGRITY_FAILED" : "FAILED",
          error: message,
          history: history(message),
        },
      });
    }
  }
}
