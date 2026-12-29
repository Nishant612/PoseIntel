import {
  Body,
  ConflictException,
  Controller,
  Delete,
  Param,
  ParseUUIDPipe,
  Post,
  HttpCode,
  NotFoundException,
} from "@nestjs/common";
import { randomUUID } from "node:crypto";
import { Video, UploadState } from "@prisma/client";
import { Db } from "../db";
import { Admin, Org } from "../auth";
import { log } from "../telemetry";
import { Storage } from "./storage";
import {
  Part,
  PartNumber,
  Start,
  Stop,
  Identity,
  checkOpen,
  limits,
  bytes,
  count,
  history,
} from "./config";
import { Jobs } from "./jobs";

const Id = () => Param("id", ParseUUIDPipe);
const resumable: UploadState[] = [
  "PAUSED",
  "FAILED",
  "UPLOADING",
  "INTEGRITY_FAILED",
];
const key = (org: string) => "videos/" + org + "/" + randomUUID() + ".mp4";
function session(v: Video, parts: Part[] = []) {
  return {
    id: v.id,
    status: v.status,
    chunk: v.chunk,
    completed: parts.map((p) => p.number),
  };
}
@Controller()
export class Uploads {
  constructor(
    private db: Db,
    private storage: Storage,
    private jobs: Jobs,
  ) {}
  private async find(orgId: string, id: string) {
    const v = await this.db.video.findFirst({ where: { id, orgId } });
    if (!v) throw new NotFoundException("Video not found");
    return v;
  }
  // Only the request that claims the current state may perform external side effects.
  private async claim(v: Video, status: UploadState) {
    const result = await this.db.video.updateMany({
      where: {
        id: v.id,
        status: v.status,
        updatedAt: v.updatedAt,
        job: { not: "PROCESSING" },
      },
      data: { status },
    });
    if (!result.count)
      throw new ConflictException("Video changed. Refresh and try again.");
  }
  private async fail(id: string, message: string) {
    log(message, { id });
    await this.db.video.update({
      where: { id },
      data: { status: "FAILED", error: message, history: history(message) },
    });
  }
  private async open(v: Video) {
    const multipart = await this.storage.create(v);
    return session(
      await this.db.video.update({
        where: { id: v.id },
        data: {
          multipart,
          status: "UPLOADING",
          progress: 0,
          error: null,
          stored: false,
          parts: { deleteMany: {} },
        },
      }),
    );
  }
  @Admin()
  @Post("uploads/initiate")
  async start(@Org() orgId: string, @Body() input: Start) {
    if (
      input.deviceId &&
      !(await this.db.device.count({
        where: { orgId, id: input.deviceId, archived: false },
      }))
    )
      throw new NotFoundException("Device not available");
    const { filename, mime, requestId, ...identity } = input;
    const duplicate = await this.db.video.findUnique({
      where: { orgId_sha256: { orgId, sha256: input.sha256 } },
    });
    if (duplicate) {
      // The client keeps one request ID across transient retries, including lost responses.
      if (
        requestId === duplicate.id &&
        ["UPLOADING", "FAILED"].includes(duplicate.status)
      )
        return this.resume(orgId, duplicate.id, input);
      log("Duplicate detected", { id: duplicate.id });
      await this.db.activityLog.create({
        data: { videoId: duplicate.id, message: "Duplicate upload prevented" },
      });
      throw new ConflictException(
        "Already registered. Resume or open the original in Video Library.",
      );
    }
    const v = await this.db.video.create({
      data: {
        ...identity,
        id: requestId || randomUUID(),
        filename: filename.replace(/[^a-zA-Z0-9._ -]/g, "_"),
        orgId,
        key: key(orgId),
        chunk: limits.chunk,
        history: history("Upload initiated"),
      },
    });
    log("Upload initiated", { id: v.id });
    try {
      return await this.open(v);
    } catch (e) {
      await this.fail(
        v.id,
        "Could not start multipart upload. Retry from the library.",
      );
      throw e;
    }
  }
  @Admin()
  @Post("uploads/:id/presign")
  async sign(@Org() org: string, @Id() id: string, @Body() p: PartNumber) {
    const v = await this.find(org, id);
    checkOpen(v);
    return { url: await this.storage.sign(v, p.number) };
  }
  @Admin()
  @Post("uploads/:id/parts")
  async part(@Org() org: string, @Id() id: string, @Body() p: Part) {
    const v = await this.find(org, id);
    checkOpen(v);
    bytes(v, p.number);
    return this.db.$transaction(async (tx) => {
      // Serialize concurrent acknowledgements on this video to avoid losing progress.
      const lock = await tx.video.updateMany({
        where: { id, status: "UPLOADING", multipart: v.multipart },
        data: { updatedAt: new Date() },
      });
      if (!lock.count) throw new ConflictException("Session closed");
      await tx.uploadPart.upsert({
        where: { videoId_number: { videoId: id, number: p.number } },
        create: { videoId: id, ...p },
        update: { etag: p.etag },
      });
      const total = await tx.uploadPart.count({ where: { videoId: id } });
      const last = await tx.uploadPart.count({
        where: { videoId: id, number: count(v) },
      });
      const progress = Math.floor(
        (100 * ((total - last) * v.chunk + last * bytes(v, count(v)))) / v.size,
      );
      return tx.video.update({
        where: { id },
        data: { progress },
        select: { progress: true },
      });
    });
  }
  @Admin()
  @Post("uploads/:id/abort")
  async stop(@Org() org: string, @Id() id: string, @Body() input: Stop) {
    const v = await this.find(org, id);
    const retry = input.reason === "RETRY";
    const message = retry
      ? "Retry attempted"
      : input.reason === "FAILED"
        ? "Transfer failed. Reselect the file to retry."
        : "Upload paused";
    log(message, { id });
    if (input.reason === "RETRY")
      return this.db.activityLog.create({ data: { videoId: id, message } });
    if (v.status === "UPLOADING")
      await this.db.video.updateMany({
        where: { id, status: "UPLOADING" },
        data: {
          status: input.reason,
          error: input.reason === "FAILED" ? message : null,
        },
      });
    await this.db.activityLog.create({ data: { videoId: id, message } });
    return { id };
  }
  private async verify(id: string) {
    const v = await this.db.video.update({
      where: { id },
      data: {
        status: "VERIFYING",
        stored: true,
        multipart: null,
        progress: 100,
        error: null,
        history: history("Upload completed"),
      },
    });
    log("Upload completed", { id });
    this.jobs.verify(v);
    return session(v);
  }
  @Admin()
  @Post("uploads/:id/resume")
  async resume(@Org() org: string, @Id() id: string, @Body() input: Identity) {
    let v = await this.find(org, id);
    if (v.size !== input.size || v.sha256 !== input.sha256)
      throw new ConflictException("Select the same file to resume.");
    if (!resumable.includes(v.status))
      throw new ConflictException("Cannot resume now.");
    await this.claim(v, "STARTING");
    try {
      log("Retry attempted", { id });
      await this.db.activityLog.create({
        data: { videoId: id, message: "Resume requested" },
      });
      if (v.status === "INTEGRITY_FAILED") {
        await this.storage.remove(v);
        v = await this.db.video.update({
          where: { id },
          data: { key: key(org), stored: false, multipart: null, progress: 0 },
        });
      }
      if (v.stored) return await this.verify(id);
      if (!v.multipart) return await this.open(v);
      const parts = await this.storage.list(v);
      if (parts === "stored") return await this.verify(id);
      if (parts === "expired") return await this.open(v);
      const progress = Math.floor(
        (parts.reduce((n, p) => n + bytes(v, p.number), 0) * 100) / v.size,
      );
      return session(
        await this.db.video.update({
          where: { id },
          data: {
            status: "UPLOADING",
            error: null,
            progress,
            parts: { deleteMany: {}, create: parts },
          },
        }),
        parts,
      );
    } catch (e) {
      await this.fail(id, "Could not resume. Check storage and retry.");
      throw e;
    }
  }
  @Admin()
  @Post("uploads/:id/complete")
  @HttpCode(202)
  async complete(@Org() org: string, @Id() id: string) {
    const v = await this.find(org, id);
    if (["COMPLETING", "VERIFYING", "READY"].includes(v.status))
      return session(v);
    if (v.status !== "FAILED" || !v.multipart) checkOpen(v);
    await this.claim(v, "COMPLETING");
    try {
      const parts = await this.storage.list(v);
      if (
        parts === "expired" ||
        (parts !== "stored" && parts.length !== count(v))
      )
        throw new ConflictException("Missing parts. Resume this upload.");
      if (parts !== "stored") await this.storage.complete(v, parts);
      return await this.verify(id);
    } catch (e) {
      await this.fail(
        id,
        "Completion failed. Resume to reconcile with storage.",
      );
      throw e;
    }
  }
  @Admin()
  @Delete("videos/:id")
  async remove(@Org() org: string, @Id() id: string) {
    const v = await this.find(org, id);
    if (![...resumable, "READY", "DELETING"].includes(v.status))
      throw new ConflictException("Wait for the operation to finish.");
    await this.claim(v, "DELETING");
    await this.storage.remove(v);
    await this.db.video.delete({ where: { id } });
    return { id };
  }
}
