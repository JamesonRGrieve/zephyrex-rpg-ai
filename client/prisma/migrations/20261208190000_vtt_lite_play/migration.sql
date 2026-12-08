-- CreateTable
CREATE TABLE "VttAbilityRoll" (
    "id" TEXT NOT NULL PRIMARY KEY,
    "createdById" TEXT NOT NULL,
    "personId" TEXT NOT NULL,
    "scores" TEXT NOT NULL,
    "dice" TEXT NOT NULL,
    "isUsed" BOOLEAN NOT NULL DEFAULT false,
    "createdAt" DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" DATETIME NOT NULL,
    "updatedById" TEXT
);

-- CreateTable
CREATE TABLE "VttEncounter" (
    "id" TEXT NOT NULL PRIMARY KEY,
    "createdById" TEXT NOT NULL,
    "campaignId" TEXT NOT NULL,
    "sceneId" TEXT,
    "name" TEXT,
    "status" TEXT NOT NULL DEFAULT 'setup',
    "round" INTEGER NOT NULL DEFAULT 0,
    "currentCombatantId" TEXT,
    "lastHostileRound" INTEGER,
    "createdAt" DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" DATETIME NOT NULL,
    "updatedById" TEXT
);

-- CreateTable
CREATE TABLE "VttCombatant" (
    "id" TEXT NOT NULL PRIMARY KEY,
    "createdById" TEXT NOT NULL,
    "encounterId" TEXT NOT NULL,
    "personId" TEXT,
    "sceneTokenId" TEXT,
    "name" TEXT,
    "initiative" REAL,
    "tiebreak" REAL,
    "rollOff" INTEGER,
    "isDefeated" BOOLEAN NOT NULL DEFAULT false,
    "isHidden" BOOLEAN NOT NULL DEFAULT false,
    "hp" INTEGER,
    "hpMax" INTEGER,
    "reactionRound" INTEGER,
    "actionRound" INTEGER,
    "disposition" TEXT,
    "hostileTo" TEXT,
    "createdAt" DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" DATETIME NOT NULL,
    "updatedById" TEXT,
    CONSTRAINT "VttCombatant_encounterId_fkey" FOREIGN KEY ("encounterId") REFERENCES "VttEncounter" ("id") ON DELETE CASCADE ON UPDATE CASCADE
);

-- CreateTable
CREATE TABLE "VttCharacterState" (
    "id" TEXT NOT NULL PRIMARY KEY,
    "createdById" TEXT NOT NULL,
    "personId" TEXT NOT NULL,
    "hp" INTEGER,
    "hitDiceSpent" INTEGER NOT NULL DEFAULT 0,
    "exhaustion" INTEGER NOT NULL DEFAULT 0,
    "conditions" TEXT,
    "slotsSpent" TEXT,
    "pactSpent" INTEGER NOT NULL DEFAULT 0,
    "createdAt" DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" DATETIME NOT NULL,
    "updatedById" TEXT
);

-- CreateIndex
CREATE INDEX "VttAbilityRoll_personId_idx" ON "VttAbilityRoll"("personId");

-- CreateIndex
CREATE INDEX "VttAbilityRoll_createdById_idx" ON "VttAbilityRoll"("createdById");

-- CreateIndex
CREATE INDEX "VttEncounter_campaignId_idx" ON "VttEncounter"("campaignId");

-- CreateIndex
CREATE INDEX "VttEncounter_createdById_idx" ON "VttEncounter"("createdById");

-- CreateIndex
CREATE INDEX "VttCombatant_encounterId_idx" ON "VttCombatant"("encounterId");

-- CreateIndex
CREATE INDEX "VttCombatant_personId_idx" ON "VttCombatant"("personId");

-- CreateIndex
CREATE INDEX "VttCombatant_createdById_idx" ON "VttCombatant"("createdById");

-- CreateIndex
CREATE INDEX "VttCharacterState_personId_idx" ON "VttCharacterState"("personId");

-- CreateIndex
CREATE INDEX "VttCharacterState_createdById_idx" ON "VttCharacterState"("createdById");
