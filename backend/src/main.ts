import "reflect-metadata";
import { start, requestTrace, shutdown } from "./telemetry";
import {
  controls,
  secret as readSecret,
  unavailable,
  OpenCircuit,
} from "./resilience";
import { ensureAdmin } from "./bootstrap";
import { Media } from "./ingestion/media";
import { Library } from "./ingestion/library";
import { Uploads } from "./ingestion/uploads";
import { Storage } from "./ingestion/storage";
import { Jobs } from "./ingestion/jobs";
import { Monitoring, MonitoringController } from "./monitoring";
import { contracts } from "./contracts";
import {
  ArgumentsHost,
  Catch,
  ExceptionFilter,
  HttpException,
  Module,
  ValidationPipe,
} from "@nestjs/common";
import { APP_GUARD, NestFactory } from "@nestjs/core";
import { JwtModule } from "@nestjs/jwt";
import { DocumentBuilder, SwaggerModule } from "@nestjs/swagger";
import { Prisma } from "@prisma/client";
import { Db } from "./db";
import { AuthController, Access } from "./auth";
import {
  OrganizationController,
  CameraController,
  RecordsController,
} from "./resources";

@Catch()
class Errors implements ExceptionFilter {
  catch(error: unknown, host: ArgumentsHost) {
    let statusCode = 500;
    let message = "Internal server error";
    if (error instanceof HttpException) {
      statusCode = error.getStatus();
      const response = error.getResponse();
      const detail =
        typeof response === "string"
          ? response
          : (response as { message?: string | string[] }).message;
      message = Array.isArray(detail)
        ? detail.join(", ")
        : detail || error.message;
    } else if (error instanceof Prisma.PrismaClientKnownRequestError) {
      if (error.code === "P2002") {
        statusCode = 409;
        message = "Record already exists";
      }
      if (error.code === "P2025") {
        statusCode = 404;
        message = "Record not found";
      }
      if (error.code === "P2003") {
        statusCode = 409;
        message = "Invalid reference or record in use";
      }
      if (["P1001", "P2024"].includes(error.code)) {
        statusCode = 503;
        message = "Database unavailable";
      }
    }
    // PostgreSQL 19 reports RESTRICT as SQLSTATE 23001 with Prisma 6.
    if (
      error instanceof Prisma.PrismaClientUnknownRequestError &&
      error.message.includes('PostgresError { code: "23001"')
    ) {
      statusCode = 409;
      message = "Record is still in use";
    }
    if (unavailable(error) || error instanceof OpenCircuit) {
      statusCode = 503;
      message = "Dependency unavailable";
    }
    host
      .switchToHttp()
      .getResponse()
      .status(statusCode)
      .json({ statusCode, message });
  }
}

@Module({
  imports: [
    JwtModule.registerAsync({
      useFactory: () => {
        const secret = readSecret("JWT_SECRET");
        if (!secret || secret.length < 32)
          throw new Error("Set JWT_SECRET to at least 32 random characters");
        return {
          secret,
          signOptions: {
            algorithm: "HS256" as const,
            expiresIn: 3600,
            issuer: "poseintel",
            audience: "poseintel-api",
          },
        };
      },
    }),
  ],
  controllers: [
    MonitoringController,
    Media,
    Library,
    Uploads,
    AuthController,
    CameraController,
    OrganizationController,
    RecordsController,
  ],
  providers: [
    Monitoring,
    Storage,
    Jobs,
    {
      provide: "telemetryShutdown",
      useValue: { onApplicationShutdown: shutdown },
    },
    Db,
    { provide: APP_GUARD, useClass: Access },
  ],
})
class ApiModule {}

export async function createApp() {
  const app = await NestFactory.create(ApiModule, {
    abortOnError: false,
    logger: ["error"],
  });
  app.get(Monitoring).attach(app.getHttpServer());
  start("api", 9464);
  if (process.env.WEB_ORIGIN)
    app.enableCors({
      exposedHeaders: ["ETag"],
      origin: new URL(process.env.WEB_ORIGIN).origin,
    });
  app.use(requestTrace);
  app.use(controls(app.get(Db)));
  app.setGlobalPrefix("v1");
  app.useGlobalPipes(
    new ValidationPipe({
      whitelist: true,
      forbidNonWhitelisted: true,
      transform: true,
    }),
  );
  app.useGlobalFilters(new Errors());
  const config = new DocumentBuilder()
    .setTitle("PoseIntel API")
    .setVersion("0.2.0")
    .setDescription(
      "Organization-scoped records. Writes and user administration require ADMIN. Lists return arrays, newest first.",
    )
    .addBearerAuth()
    .build();
  const document = SwaggerModule.createDocument(app, config);
  contracts(document);
  SwaggerModule.setup("docs", app, document);
  return app;
}
if (require.main === module) {
  createApp()
    .then(async (app) => {
      await ensureAdmin(app.get(Db));
      delete process.env.ADMIN_PASSWORD;
      app.enableShutdownHooks();
      const server = app.getHttpServer();
      server.headersTimeout = 10000;
      server.requestTimeout = 15000;
      server.maxConnections = 128;
      await app.listen(
        Number(process.env.PORT || 3000),
        process.env.API_HOST || "127.0.0.1",
      );
    })
    .catch(() => {
      console.error(
        "Startup failed. Check PostgreSQL, DATABASE_URL, JWT_SECRET and admin settings.",
      );
      process.exitCode = 1;
    });
}
