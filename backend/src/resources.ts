import { InFlight } from "./inflight";
import {
  Body,
  Controller,
  Delete,
  Get,
  Param,
  ParseUUIDPipe,
  Patch,
  Post,
  Put,
  Query,
} from "@nestjs/common";
import { createHash } from "node:crypto";
import { ApiBearerAuth, ApiOperation, ApiTags } from "@nestjs/swagger";
import { Admin, Org, hash } from "./auth";
import { Db, safeUser } from "./db";
import {
  Login,
  CameraInput,
  CameraQuery,
  Page,
  Name,
  WorkerInput,
  EventInput,
  AlertInput,
  SessionInput,
} from "./dto";

export function anonymous<
  T extends { orgId: string; sessionId: string; trackId: number },
>(row: T) {
  const anonymousSlot = createHash("sha256")
    .update([row.orgId, row.sessionId, row.trackId].join(":"))
    .digest("hex")
    .slice(0, 24);
  return { ...row, anonymousSlot };
}

function page({ page, limit }: Page) {
  return {
    take: limit,
    skip: (page - 1) * limit,
    orderBy: [{ createdAt: "desc" as const }, { id: "desc" as const }],
  };
}
@ApiTags("Organization")
@ApiBearerAuth()
@Controller()
export class OrganizationController {
  constructor(private db: Db) {}
  @Get("organization")
  organization(@Org() id: string) {
    return this.db.organization.findUniqueOrThrow({ where: { id } });
  }
  @Admin()
  @Patch("organization")
  rename(@Org() id: string, @Body() data: Name) {
    return this.db.organization.update({
      where: { id },
      data: { name: data.name },
    });
  }
  @Admin()
  @Get("users")
  users(@Org() orgId: string, @Query() query: Page) {
    return this.db.user.findMany({
      where: { orgId },
      select: safeUser,
      ...page(query),
    });
  }
  @Admin()
  @Post("users")
  @ApiOperation({ summary: "Create a viewer in the current organization" })
  async invite(@Org() orgId: string, @Body() input: Login) {
    return this.db.user.create({
      data: {
        orgId,
        email: input.email,
        passwordHash: await hash(input.password),
      },
      select: safeUser,
    });
  }
}

@ApiBearerAuth()
@ApiTags("Cameras")
@Controller("cameras")
export class CameraController {
  private readonly lists = new InFlight<import("@prisma/client").Camera[]>();
  private async changed<T>(write: PromiseLike<T>) {
    const result = await write;
    this.lists.invalidate();
    return result;
  }
  constructor(private db: Db) {}
  @Get()
  list(@Org() orgId: string, @Query() query: CameraQuery) {
    const key = JSON.stringify([
      orgId,
      query.page,
      query.limit,
      query.kind,
      query.q,
    ]);
    return this.lists.read(key, () =>
      this.db.camera.findMany({
        where: {
          orgId,
          kind: query.kind,
          name: { contains: query.q, mode: "insensitive" },
        },
        ...page(query),
      }),
    );
  }
  @Get(":id")
  detail(@Org() orgId: string, @Param("id", ParseUUIDPipe) id: string) {
    return this.db.camera.findUniqueOrThrow({
      where: { orgId_id: { orgId, id } },
    });
  }
  @Admin()
  @Post()
  create(@Org() orgId: string, @Body() data: CameraInput) {
    return this.changed(this.db.camera.create({ data: { ...data, orgId } }));
  }
  @Admin()
  @Put(":id")
  replace(
    @Org() orgId: string,
    @Param("id", ParseUUIDPipe) id: string,
    @Body() data: CameraInput,
  ) {
    return this.changed(
      this.db.camera.update({
        where: { orgId_id: { orgId, id } },
        data: { name: data.name, kind: data.kind, source: data.source },
      }),
    );
  }
  @Admin()
  @Delete(":id")
  remove(@Org() orgId: string, @Param("id", ParseUUIDPipe) id: string) {
    return this.changed(
      this.db.camera.delete({ where: { orgId_id: { orgId, id } } }),
    );
  }
}

@ApiBearerAuth()
@ApiTags("Records")
@Controller()
export class RecordsController {
  constructor(private db: Db) {}
  @Get("workers")
  workers(@Org() orgId: string, @Query() query: Page) {
    return this.db.worker.findMany({ where: { orgId }, ...page(query) });
  }
  @Post("workers")
  @Admin()
  worker(@Org() orgId: string, @Body() data: WorkerInput) {
    return this.db.worker.create({ data: { ...data, orgId } });
  }
  @Get("sessions")
  sessions(@Org() orgId: string, @Query() query: Page) {
    return this.db.session.findMany({ where: { orgId }, ...page(query) });
  }
  @Post("sessions")
  @Admin()
  session(@Org() orgId: string, @Body() data: SessionInput) {
    return this.db.session.create({ data: { ...data, orgId } });
  }
  @Patch("sessions/:id/end")
  @Admin()
  end(@Org() orgId: string, @Param("id", ParseUUIDPipe) id: string) {
    return this.db.session.update({
      where: { id, orgId, endedAt: null, allocation: null },
      data: { endedAt: new Date() },
    });
  }
  @Get("events")
  events(@Org() orgId: string, @Query() query: Page) {
    return this.db.behaviorEvent
      .findMany({ where: { orgId }, ...page(query) })
      .then((rows) => rows.map(anonymous));
  }
  @Post("events")
  @Admin()
  event(@Org() orgId: string, @Body() data: EventInput) {
    return this.db.behaviorEvent
      .create({ data: { ...data, orgId } })
      .then(anonymous);
  }
  @Get("alerts")
  alerts(@Org() orgId: string, @Query() query: Page) {
    return this.db.alert.findMany({ where: { orgId }, ...page(query) });
  }
  @Post("alerts")
  @Admin()
  alert(@Org() orgId: string, @Body() data: AlertInput) {
    return this.db.alert.create({ data: { ...data, orgId } });
  }
}
