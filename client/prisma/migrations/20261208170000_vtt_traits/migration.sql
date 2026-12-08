-- CreateTable
CREATE TABLE "VttTrait" (
    "id" TEXT NOT NULL PRIMARY KEY,
    "createdById" TEXT NOT NULL,
    "name" TEXT NOT NULL,
    "description" TEXT,
    "kind" TEXT,
    "slug" TEXT,
    "gameSystemId" TEXT,
    "campaignId" TEXT,
    "defaultDurationSeconds" INTEGER,
    "createdAt" DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" DATETIME NOT NULL,
    "updatedById" TEXT
);

-- CreateTable
CREATE TABLE "VttPersonTrait" (
    "id" TEXT NOT NULL PRIMARY KEY,
    "createdById" TEXT NOT NULL,
    "personId" TEXT NOT NULL,
    "traitId" TEXT NOT NULL,
    "value" REAL,
    "rank" INTEGER,
    "specialisation" TEXT,
    "startedAt" DATETIME,
    "expiresAt" DATETIME,
    "sourcePersonId" TEXT,
    "sourceItemInstanceId" TEXT,
    "targetLocationId" TEXT,
    "notes" TEXT,
    "createdAt" DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" DATETIME NOT NULL,
    "updatedById" TEXT,
    CONSTRAINT "VttPersonTrait_traitId_fkey" FOREIGN KEY ("traitId") REFERENCES "VttTrait" ("id") ON DELETE CASCADE ON UPDATE CASCADE
);

-- CreateIndex
CREATE INDEX "VttTrait_gameSystemId_kind_slug_idx" ON "VttTrait"("gameSystemId", "kind", "slug");

-- CreateIndex
CREATE INDEX "VttTrait_campaignId_idx" ON "VttTrait"("campaignId");

-- CreateIndex
CREATE INDEX "VttTrait_createdById_idx" ON "VttTrait"("createdById");

-- CreateIndex
CREATE INDEX "VttPersonTrait_personId_idx" ON "VttPersonTrait"("personId");

-- CreateIndex
CREATE INDEX "VttPersonTrait_traitId_idx" ON "VttPersonTrait"("traitId");

-- CreateIndex
CREATE INDEX "VttPersonTrait_createdById_idx" ON "VttPersonTrait"("createdById");
