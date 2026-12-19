-- CreateEnum
CREATE TYPE "Role" AS ENUM ('ADMIN', 'VIEWER');

-- CreateEnum
CREATE TYPE "CameraKind" AS ENUM ('RTSP', 'FILE', 'WEBCAM');

-- CreateTable
CREATE TABLE "Organization" (
    "id" UUID NOT NULL,
    "name" TEXT NOT NULL,
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT "Organization_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "User" (
    "id" UUID NOT NULL,
    "orgId" UUID NOT NULL,
    "email" TEXT NOT NULL,
    "passwordHash" TEXT NOT NULL,
    "role" "Role" NOT NULL DEFAULT 'VIEWER',
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT "User_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "Camera" (
    "id" UUID NOT NULL,
    "orgId" UUID NOT NULL,
    "name" TEXT NOT NULL,
    "kind" "CameraKind" NOT NULL,
    "source" TEXT NOT NULL,
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" TIMESTAMP(3) NOT NULL,

    CONSTRAINT "Camera_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "Worker" (
    "id" UUID NOT NULL,
    "orgId" UUID NOT NULL,
    "name" TEXT NOT NULL,
    "capacity" INTEGER NOT NULL,
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT "Worker_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "Session" (
    "id" UUID NOT NULL,
    "orgId" UUID NOT NULL,
    "cameraId" UUID NOT NULL,
    "workerId" UUID NOT NULL,
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "endedAt" TIMESTAMP(3),

    CONSTRAINT "Session_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "BehaviorEvent" (
    "id" UUID NOT NULL,
    "orgId" UUID NOT NULL,
    "sessionId" UUID NOT NULL,
    "trackId" INTEGER NOT NULL,
    "label" TEXT NOT NULL,
    "confidence" DOUBLE PRECISION NOT NULL,
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT "BehaviorEvent_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "Alert" (
    "id" UUID NOT NULL,
    "orgId" UUID NOT NULL,
    "eventId" UUID NOT NULL,
    "message" TEXT NOT NULL,
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT "Alert_pkey" PRIMARY KEY ("id")
);

-- CreateIndex
CREATE UNIQUE INDEX "User_email_key" ON "User"("email");

-- CreateIndex
CREATE INDEX "User_orgId_createdAt_id_idx" ON "User"("orgId", "createdAt", "id");

-- CreateIndex
CREATE INDEX "Camera_orgId_createdAt_id_idx" ON "Camera"("orgId", "createdAt", "id");

-- CreateIndex
CREATE UNIQUE INDEX "Camera_orgId_id_key" ON "Camera"("orgId", "id");

-- CreateIndex
CREATE UNIQUE INDEX "Camera_orgId_name_key" ON "Camera"("orgId", "name");

-- CreateIndex
CREATE INDEX "Worker_orgId_createdAt_id_idx" ON "Worker"("orgId", "createdAt", "id");

-- CreateIndex
CREATE UNIQUE INDEX "Worker_orgId_id_key" ON "Worker"("orgId", "id");

-- CreateIndex
CREATE UNIQUE INDEX "Worker_orgId_name_key" ON "Worker"("orgId", "name");

-- CreateIndex
CREATE INDEX "Session_orgId_cameraId_createdAt_idx" ON "Session"("orgId", "cameraId", "createdAt");

-- CreateIndex
CREATE INDEX "Session_orgId_workerId_idx" ON "Session"("orgId", "workerId");

-- CreateIndex
CREATE INDEX "Session_orgId_createdAt_id_idx" ON "Session"("orgId", "createdAt", "id");

-- CreateIndex
CREATE UNIQUE INDEX "Session_orgId_id_key" ON "Session"("orgId", "id");

-- CreateIndex
CREATE INDEX "BehaviorEvent_orgId_sessionId_createdAt_idx" ON "BehaviorEvent"("orgId", "sessionId", "createdAt");

-- CreateIndex
CREATE INDEX "BehaviorEvent_orgId_createdAt_id_idx" ON "BehaviorEvent"("orgId", "createdAt", "id");

-- CreateIndex
CREATE UNIQUE INDEX "BehaviorEvent_orgId_id_key" ON "BehaviorEvent"("orgId", "id");

-- CreateIndex
CREATE INDEX "Alert_orgId_eventId_idx" ON "Alert"("orgId", "eventId");

-- CreateIndex
CREATE INDEX "Alert_orgId_createdAt_id_idx" ON "Alert"("orgId", "createdAt", "id");

-- AddForeignKey
ALTER TABLE "User" ADD CONSTRAINT "User_orgId_fkey" FOREIGN KEY ("orgId") REFERENCES "Organization"("id") ON DELETE RESTRICT ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "Camera" ADD CONSTRAINT "Camera_orgId_fkey" FOREIGN KEY ("orgId") REFERENCES "Organization"("id") ON DELETE RESTRICT ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "Worker" ADD CONSTRAINT "Worker_orgId_fkey" FOREIGN KEY ("orgId") REFERENCES "Organization"("id") ON DELETE RESTRICT ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "Session" ADD CONSTRAINT "Session_orgId_cameraId_fkey" FOREIGN KEY ("orgId", "cameraId") REFERENCES "Camera"("orgId", "id") ON DELETE RESTRICT ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "Session" ADD CONSTRAINT "Session_orgId_workerId_fkey" FOREIGN KEY ("orgId", "workerId") REFERENCES "Worker"("orgId", "id") ON DELETE RESTRICT ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "BehaviorEvent" ADD CONSTRAINT "BehaviorEvent_orgId_sessionId_fkey" FOREIGN KEY ("orgId", "sessionId") REFERENCES "Session"("orgId", "id") ON DELETE RESTRICT ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "Alert" ADD CONSTRAINT "Alert_orgId_eventId_fkey" FOREIGN KEY ("orgId", "eventId") REFERENCES "BehaviorEvent"("orgId", "id") ON DELETE RESTRICT ON UPDATE CASCADE;

ALTER TABLE "Worker" ADD CONSTRAINT "positive_capacity" CHECK ("capacity" BETWEEN 1 AND 1024);
ALTER TABLE "Session" ADD CONSTRAINT "chronological_session" CHECK ("endedAt" >= "createdAt");
ALTER TABLE "BehaviorEvent" ADD CONSTRAINT "valid_estimate" CHECK ("confidence" BETWEEN 0 AND 1 AND "trackId" >= 0);
