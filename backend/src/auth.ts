import { InFlight } from "./inflight";
import {
  Body,
  CanActivate,
  Controller,
  ExecutionContext,
  ForbiddenException,
  Injectable,
  Post,
  SetMetadata,
  UnauthorizedException,
  createParamDecorator,
  HttpCode,
} from "@nestjs/common";
import { Circuit, unavailable } from "./resilience";
import { Reflector } from "@nestjs/core";
import { JwtService } from "@nestjs/jwt";
import { ApiOperation, ApiTags } from "@nestjs/swagger";
import { randomBytes, scrypt, timingSafeEqual } from "node:crypto";
import { promisify } from "node:util";
import { Db, safeUser } from "./db";
import { Login, Register, Join } from "./dto";

const derive = promisify(scrypt);
export async function hash(
  password: string,
  salt = randomBytes(16).toString("hex"),
) {
  const key = (await derive(password, salt, 64)) as Buffer;
  return salt + ":" + key.toString("hex");
}

export const Admin = () => SetMetadata("admin", true);
export const Org = createParamDecorator(
  (_, ctx) => ctx.switchToHttp().getRequest().user.orgId,
);
@Injectable()
export class Access implements CanActivate {
  private readonly circuit = new Circuit();
  private readonly users = new InFlight<
    | import("@prisma/client").Prisma.UserGetPayload<{
        select: typeof safeUser;
      }>
    | null
  >();
  constructor(
    private db: Db,
    private jwt: JwtService,
    private reflector: Reflector,
  ) {}
  async canActivate(ctx: ExecutionContext) {
    if (this.reflector.get("public", ctx.getClass())) return true;
    const req = ctx.switchToHttp().getRequest();
    const token = /^Bearer (\S+)$/i.exec(req.headers.authorization ?? "")?.[1];
    if (!token) throw new UnauthorizedException();
    let sub: string;
    try {
      const payload = await this.jwt.verifyAsync(token, {
        algorithms: ["HS256"],
        issuer: "poseintel",
        audience: "poseintel-api",
      });
      if (typeof payload.sub !== "string" || !payload.exp) throw new Error();
      sub = payload.sub;
    } catch {
      throw new UnauthorizedException();
    }
    req.user = await this.users.read(sub, () =>
      this.circuit.run(
        async () =>
          await this.db.user.findUnique({
            where: { id: sub },
            select: safeUser,
          }),
        unavailable,
      ),
    );
    if (!req.user) throw new UnauthorizedException();
    if (
      this.reflector.get("admin", ctx.getHandler()) &&
      req.user.role !== "ADMIN"
    )
      throw new ForbiddenException();
    return true;
  }
}

@ApiTags("Authentication")
@SetMetadata("public", true)
@Controller("auth")
export class AuthController {
  constructor(
    private db: Db,
    private jwt: JwtService,
  ) {}
  private async token(sub: string) {
    return {
      accessToken: await this.jwt.signAsync({ sub }),
      tokenType: "Bearer",
      expiresIn: 3600,
    };
  }
  @Post("register")
  @ApiOperation({
    summary: "Create a new organization and its first administrator atomically",
  })
  async register(@Body() input: Register) {
    if (
      process.env.MONGODB_URI ||
      process.env.ADMIN_EMAIL ||
      process.env.S3_BUCKET ||
      process.env.PRIVATE_DEMO === "1"
    )
      throw new ForbiddenException("Registration closed");
    const passwordHash = await hash(input.password);
    const user = await this.db.$transaction(async (tx) => {
      const org = await tx.organization.create({
        data: { name: input.organization },
      });
      return tx.user.create({
        data: {
          email: input.email,
          passwordHash,
          role: "ADMIN",
          orgId: org.id,
        },
        select: safeUser,
      });
    });
    return this.token(user.id);
  }
  @Post("join")
  @ApiOperation({ summary: "Join the configured organization as a viewer" })
  async join(@Body() input: Join) {
    const code = process.env.VIEWER_INVITE_CODE;
    const email = process.env.ADMIN_EMAIL?.trim().toLowerCase();
    const denied = new ForbiddenException(
      "Check your invitation or contact the administrator.",
    );
    if (
      !email ||
      !code ||
      code.length < 16 ||
      Buffer.byteLength(code) !== Buffer.byteLength(input.inviteCode) ||
      !timingSafeEqual(Buffer.from(code), Buffer.from(input.inviteCode))
    )
      throw denied;
    const owner = await this.db.user.findUnique({
      where: { email },
      select: { orgId: true, role: true },
    });
    if (owner?.role !== "ADMIN") throw denied;
    const user = await this.db.user.create({
      data: {
        orgId: owner.orgId,
        role: "VIEWER",
        email: input.email,
        passwordHash: await hash(input.password),
      },
      select: { id: true },
    });
    return this.token(user.id);
  }
  @Post("login")
  @HttpCode(200)
  async login(@Body() input: Login) {
    const user = await this.db.user.findUnique({
      where: { email: input.email },
    });
    const candidate = await hash(
      input.password,
      user?.passwordHash.split(":")[0],
    );
    if (
      !user ||
      !timingSafeEqual(Buffer.from(candidate), Buffer.from(user.passwordHash))
    )
      throw new UnauthorizedException("Invalid credentials");
    return this.token(user.id);
  }
}
