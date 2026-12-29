import {
  Controller,
  Req,
  Body,
  Get,
  Post,
  Delete,
  Patch,
  Param,
  Query,
  ParseUUIDPipe,
  NotFoundException,
} from "@nestjs/common";
import {
  IsOptional,
  IsEnum,
  IsUUID,
  IsString,
  MaxLength,
  IsInt,
  Min,
  Max,
} from "class-validator";
import { Type } from "class-transformer";
import { Prisma, UploadState } from "@prisma/client";
import { Admin, Org } from "../auth";
import { Db } from "../db";
import { log } from "../telemetry";
import { Storage } from "./storage";
import { Jobs } from "./jobs";
import { HttpCode } from "@nestjs/common";
import { Inventory, limits } from "./config";

class Filters {
  @IsOptional() @IsUUID() deviceId?: string;
  @IsOptional() @IsEnum(UploadState) status?: UploadState;
  @IsOptional() @IsString() @MaxLength(180) search?: string;
  @Type(() => Number) @IsInt() @Min(1) @Max(1000000) page = 1;
}
const Id = () => Param("id", ParseUUIDPipe);
const columns = {
  id: true,
  filename: true,
  device: { select: { name: true } },
  size: true,
  status: true,
  progress: true,
  job: true,
  createdAt: true,
  error: true,
};
@Controller()
export class Library {
  constructor(
    private db: Db,
    private jobs: Jobs,
    private storage: Storage,
  ) {}
  @Admin()
  @Post("videos/:id/analyze")
  @HttpCode(202)
  analyze(@Org() orgId: string, @Id() id: string) {
    return this.jobs.start(orgId, id);
  }
  @Admin()
  @Post("videos/:id/playback-analysis")
  @HttpCode(202)
  upgrade(@Org() orgId: string, @Id() id: string) {
    return this.jobs.start(orgId, id, true);
  }
  @Get("videos/:id/playback")
  async playback(@Org() orgId: string, @Id() id: string) {
    const video = await this.db.video.findFirst({
      where: { id, orgId, status: "READY", job: "DONE" },
    });
    if (!video) throw new NotFoundException("Analyzed video not found");
    return { url: await this.storage.playback(video) };
  }
  @Get("devices")
  devices(@Org() orgId: string) {
    return this.db.device.findMany({
      where: { orgId },
      orderBy: { name: "asc" },
    });
  }
  @Post("devices")
  @Admin()
  async create(@Org() orgId: string, @Body() data: Inventory) {
    const device = await this.db.device.create({ data: { ...data, orgId } });
    log("Device registered", { id: device.id });
    return device;
  }
  @Patch("devices/:id")
  @Admin()
  edit(@Org() orgId: string, @Id() id: string, @Body() data: Inventory) {
    return this.db.device.update({
      where: { orgId, id, archived: false },
      data,
    });
  }
  @Delete("devices/:id")
  @Admin()
  archive(@Org() orgId: string, @Id() id: string) {
    return this.db.device.update({
      where: { orgId, id },
      data: { archived: true },
    });
  }
  @Get("videos")
  async videos(@Org() orgId: string, @Query() filters: Filters) {
    const { deviceId, status, search, page } = filters;
    const where: Prisma.VideoWhereInput = {
      orgId,
      deviceId,
      status,
      filename: {
        contains: search?.replace(/[\\%_]/g, "\\$&"),
        mode: "insensitive",
      },
    };
    const [items, total] = await this.db.$transaction([
      this.db.video.findMany({
        where,
        select: columns,
        orderBy: [{ createdAt: "desc" }, { id: "desc" }],
        skip: (page - 1) * 10,
        take: 10,
      }),
      this.db.video.count({ where }),
    ]);
    return { items, total };
  }
  @Get("videos/:id")
  async detail(@Org() orgId: string, @Id() id: string) {
    const video = await this.db.video.findFirst({
      where: { id, orgId },
      select: {
        ...columns,
        sha256: true,
        results: true,
        updatedAt: true,
        history: { orderBy: { createdAt: "desc" }, take: 100 },
      },
    });
    if (!video) throw new NotFoundException("Video not found");
    return video;
  }
  @Get("dashboard")
  async metrics(@Org() orgId: string, @Req() req: { user: { role: string } }) {
    const day = new Date();
    day.setUTCHours(0, 0, 0, 0);
    const start = new Date(day.getTime() - 6 * 86400000);
    const [groups, jobs, storage, days, active] = await this.db.$transaction(
      [
        this.db.$queryRaw<
          { status: string; n: number }[]
        >`SELECT status::text AS status,count(*)::int AS n FROM "Video" WHERE "orgId"=${orgId}::uuid GROUP BY status`,
        this.db.video.count({ where: { orgId, job: "PROCESSING" } }),
        this.db.video.aggregate({
          where: { orgId, stored: true },
          _sum: { size: true },
        }),
        this.db.$queryRaw<
          { day: string; n: number }[]
        >`SELECT to_char("createdAt",'YYYY-MM-DD') AS day,count(*)::int AS n FROM "Video" WHERE "orgId"=${orgId}::uuid AND "createdAt">=${start} GROUP BY 1`,
        this.db.video.count({
          where: {
            orgId,
            OR: [
              { status: { in: ["STARTING", "COMPLETING", "VERIFYING"] } },
              {
                status: "UPLOADING",
                updatedAt: { gte: new Date(Date.now() - 300000) },
              },
            ],
          },
        }),
      ],
      { isolationLevel: "RepeatableRead" },
    );
    const distribution = groups;
    const n = (state: string) =>
      distribution.find((g) => g.status === state)?.n ?? 0;
    const total = distribution.reduce((sum, g) => sum + g.n, 0);
    const ready = n("READY"),
      failed = n("FAILED") + n("INTEGRITY_FAILED");
    const activity = Array.from({ length: 7 }, (_, i) => {
      const date = new Date(start.getTime() + 86400000 * i)
        .toISOString()
        .slice(0, 10);
      return {
        day: date.slice(5),
        n: days.find((row) => row.day === date)?.n ?? 0,
      };
    });
    return {
      admin: req.user.role === "ADMIN",
      total,
      ready,
      failed,
      jobs,
      storage: storage._sum.size ?? 0,
      rate:
        ready + failed ? Math.round((100 * ready) / (ready + failed)) : null,
      activity,
      distribution,
      active: !!(jobs + active),
      limits,
    };
  }
}
