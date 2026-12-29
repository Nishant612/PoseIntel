CREATE TABLE "MonitoringSession" (
  "id" UUID NOT NULL,
  "orgId" UUID NOT NULL,
  "name" TEXT NOT NULL,
  "source" TEXT NOT NULL,
  "status" TEXT NOT NULL DEFAULT 'LIVE',
  "stats" JSONB NOT NULL,
  "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
  "endedAt" TIMESTAMP(3),
  CONSTRAINT "MonitoringSession_pkey" PRIMARY KEY ("id")
);
CREATE INDEX "MonitoringSession_orgId_createdAt_idx" ON "MonitoringSession"("orgId", "createdAt");
