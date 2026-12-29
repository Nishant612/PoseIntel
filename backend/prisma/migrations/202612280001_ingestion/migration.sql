-- CreateEnum
CREATE TYPE "UploadState" AS ENUM ('STARTING', 'UPLOADING', 'PAUSED', 'FAILED', 'COMPLETING', 'VERIFYING', 'INTEGRITY_FAILED', 'READY', 'DELETING');

-- CreateEnum
CREATE TYPE "JobState" AS ENUM ('IDLE', 'PROCESSING', 'DONE', 'FAILED');

-- CreateTable
CREATE TABLE "Device" (
    "id" UUID NOT NULL,
    "orgId" UUID NOT NULL,
    "name" TEXT NOT NULL,
    "type" TEXT NOT NULL,
    "location" TEXT NOT NULL,
    "firmware" TEXT NOT NULL,
    "lastActivity" TIMESTAMP(3),
    "archived" BOOLEAN NOT NULL DEFAULT false,
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" TIMESTAMP(3) NOT NULL,

    CONSTRAINT "Device_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "Video" (
    "id" UUID NOT NULL,
    "orgId" UUID NOT NULL,
    "deviceId" UUID,
    "filename" TEXT NOT NULL,
    "key" TEXT NOT NULL,
    "size" DOUBLE PRECISION NOT NULL,
    "chunk" INTEGER NOT NULL,
    "sha256" TEXT NOT NULL,
    "multipart" TEXT,
    "status" "UploadState" NOT NULL DEFAULT 'STARTING',
    "progress" INTEGER NOT NULL DEFAULT 0,
    "stored" BOOLEAN NOT NULL DEFAULT false,
    "job" "JobState" NOT NULL DEFAULT 'IDLE',
    "results" JSONB,
    "error" TEXT,
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" TIMESTAMP(3) NOT NULL,

    CONSTRAINT "Video_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "UploadPart" (
    "videoId" UUID NOT NULL,
    "number" INTEGER NOT NULL,
    "etag" TEXT NOT NULL,
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" TIMESTAMP(3) NOT NULL,

    CONSTRAINT "UploadPart_pkey" PRIMARY KEY ("videoId","number")
);

-- CreateTable
CREATE TABLE "ActivityLog" (
    "id" UUID NOT NULL,
    "videoId" UUID NOT NULL,
    "message" TEXT NOT NULL,
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT "ActivityLog_pkey" PRIMARY KEY ("id")
);

-- CreateIndex
CREATE INDEX "Device_orgId_archived_idx" ON "Device"("orgId", "archived");

-- CreateIndex
CREATE UNIQUE INDEX "Device_orgId_id_key" ON "Device"("orgId", "id");

-- CreateIndex
CREATE UNIQUE INDEX "Video_key_key" ON "Video"("key");

-- CreateIndex
CREATE INDEX "Video_orgId_createdAt_idx" ON "Video"("orgId", "createdAt");

-- CreateIndex
CREATE INDEX "Video_orgId_status_idx" ON "Video"("orgId", "status");

-- CreateIndex
CREATE INDEX "Video_orgId_deviceId_idx" ON "Video"("orgId", "deviceId");

-- CreateIndex
CREATE UNIQUE INDEX "Video_orgId_sha256_key" ON "Video"("orgId", "sha256");

-- CreateIndex
CREATE INDEX "ActivityLog_videoId_createdAt_idx" ON "ActivityLog"("videoId", "createdAt");

-- AddForeignKey
ALTER TABLE "Device" ADD CONSTRAINT "Device_orgId_fkey" FOREIGN KEY ("orgId") REFERENCES "Organization"("id") ON DELETE RESTRICT ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "Video" ADD CONSTRAINT "Video_orgId_fkey" FOREIGN KEY ("orgId") REFERENCES "Organization"("id") ON DELETE RESTRICT ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "Video" ADD CONSTRAINT "Video_orgId_deviceId_fkey" FOREIGN KEY ("orgId", "deviceId") REFERENCES "Device"("orgId", "id") ON DELETE RESTRICT ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "UploadPart" ADD CONSTRAINT "UploadPart_videoId_fkey" FOREIGN KEY ("videoId") REFERENCES "Video"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "ActivityLog" ADD CONSTRAINT "ActivityLog_videoId_fkey" FOREIGN KEY ("videoId") REFERENCES "Video"("id") ON DELETE CASCADE ON UPDATE CASCADE;

ALTER TABLE "Video" ADD CHECK ("size" > 0 AND "size" <= 1099511627776 AND "size" = floor("size")),
 ADD CHECK ("chunk" BETWEEN 5242880 AND 134217728),
 ADD CHECK ("progress" BETWEEN 0 AND 100),
 ADD CHECK ("sha256" ~ '^[0-9a-f]{64}$'),
 ADD CHECK ("job" <> 'PROCESSING' OR "status" = 'READY');
ALTER TABLE "UploadPart" ADD CHECK ("number" BETWEEN 1 AND 10000);
ALTER TABLE "Device" ADD CHECK ("type" IN ('Webcam','Mobile camera','External camera','Other'));
-- Keep the public Supabase Data API closed. Prisma connects as the database owner.
DO $$
DECLARE t text;
BEGIN
 FOR t IN SELECT tablename FROM pg_tables WHERE schemaname=current_schema() AND tablename IN
 ('Allocation','Device','Video','UploadPart','ActivityLog','User','Organization','Camera','Session','BehaviorEvent','StreamMessage','BehaviorCount','Worker','Alert','_prisma_migrations')
 LOOP EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY',t); END LOOP;
END $$;

