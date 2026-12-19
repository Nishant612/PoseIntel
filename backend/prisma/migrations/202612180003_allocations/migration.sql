-- CreateTable
CREATE TABLE "Allocation" (
    "fence" SERIAL NOT NULL,
    "sessionId" UUID NOT NULL,
    "alias" TEXT NOT NULL,

    CONSTRAINT "Allocation_pkey" PRIMARY KEY ("fence")
);

-- CreateIndex
CREATE UNIQUE INDEX "Allocation_sessionId_key" ON "Allocation"("sessionId");

-- AddForeignKey
ALTER TABLE "Allocation" ADD CONSTRAINT "Allocation_sessionId_fkey" FOREIGN KEY ("sessionId") REFERENCES "Session"("id") ON DELETE RESTRICT ON UPDATE CASCADE;
