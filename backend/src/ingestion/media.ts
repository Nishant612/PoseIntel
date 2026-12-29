import {
  Controller,
  Get,
  Put,
  Param,
  Req,
  Res,
  SetMetadata,
  ForbiddenException,
  BadRequestException,
  NotFoundException,
} from "@nestjs/common";
import type { Request, Response } from "express";
import { timingSafeEqual } from "node:crypto";
import { pipeline } from "node:stream/promises";
import { Db } from "../db";
import { Storage } from "./storage";
import { bytes, checkOpen } from "./config";

@SetMetadata("public", true)
@Controller("media")
export class Media {
  constructor(
    private db: Db,
    private storage: Storage,
  ) {}
  // Only an authenticated organization request can obtain a scoped, short-lived ticket.
  private async authorize(req: Request, id: string, n: number) {
    const { expires, sig } = req.query;
    if (
      typeof sig !== "string" ||
      typeof expires !== "string" ||
      !/^\d+$/.test(expires) ||
      Number(expires) <= Date.now() ||
      !this.storage.grid
    )
      throw new ForbiddenException();
    const video = await this.db.video.findUnique({ where: { id } });
    if (!video) throw new NotFoundException();
    const expected = this.storage.signature(video, n, Number(expires));
    if (
      !/^[a-f0-9]{64}$/.test(sig) ||
      !timingSafeEqual(Buffer.from(sig), Buffer.from(expected))
    )
      throw new ForbiddenException();
    return video;
  }
  @Put(":id/:part")
  async upload(
    @Param("id") id: string,
    @Param("part") part: string,
    @Req() req: Request,
    @Res() res: Response,
  ) {
    if (!/^[1-9]\d{0,4}$/.test(part)) throw new BadRequestException();
    const n = Number(part),
      v = await this.authorize(req, id, n);
    checkOpen(v);
    if (Number(req.headers["content-length"]) !== bytes(v, n))
      throw new BadRequestException("Incorrect part size");
    const etag = await this.storage.grid!.put(v, n, req);
    res.set("ETag", etag).status(200).end();
  }
  @Get(":id")
  async play(
    @Param("id") id: string,
    @Req() req: Request,
    @Res() res: Response,
  ) {
    const v = await this.authorize(req, id, 0);
    if (v.status !== "READY" || v.job !== "DONE")
      throw new ForbiddenException();
    const range = req.headers.range;
    const match = range?.match(/^bytes=(\d+)-(\d*)$/);
    const start = Number(match?.[1] ?? 0),
      end = match?.[2] ? Math.min(v.size, Number(match[2]) + 1) : v.size;
    if (range && (!match || start >= end))
      return res
        .set("Content-Range", "bytes */" + v.size)
        .status(416)
        .end();
    const stream = await this.storage.grid!.read(v, start, end);
    res.set({
      "Accept-Ranges": "bytes",
      "Content-Type": "video/mp4",
      "Content-Length": String(end - start),
      "Cache-Control": "private, no-store",
    });
    if (range)
      res
        .status(206)
        .set(
          "Content-Range",
          "bytes " + start + "-" + (end - 1) + "/" + v.size,
        );
    await pipeline(stream.Body, res).catch(() => res.destroy());
  }
}
