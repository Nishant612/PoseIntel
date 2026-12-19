import { Db } from "./db";
import { z } from "zod";

// Operator-only. Keep UUID tombstones to prevent a replay from recreating purged rows.
export async function expire(
  db: Db,
  orgId: string,
  days: number,
  apply = false,
) {
  z.string().uuid().parse(orgId);
  z.number().int().min(1).max(3650).parse(days);
  const lt = new Date(Date.now() - days * 86400000);
  return db.$transaction(
    async (tx) => {
      const old = { orgId, createdAt: { lt } };
      const journal = {
        orgId,
        occurredAt: { lt },
        NOT: { payload: { equals: { expired: true } } },
      };
      const alerts = { orgId, OR: [old, { event: old }] };
      const counts = {
        alerts: await tx.alert.count({ where: alerts }),
        events: await tx.behaviorEvent.count({ where: old }),
        messages: await tx.streamMessage.count({ where: journal }),
      };
      if (apply) {
        await tx.alert.deleteMany({ where: alerts });
        await tx.behaviorEvent.deleteMany({ where: old });
        await tx.streamMessage.updateMany({
          where: journal,
          data: { payload: { expired: true } },
        });
      }
      return { orgId, days, apply, ...counts };
    },
    { isolationLevel: "Serializable", timeout: 10000 },
  );
}
if (require.main === module) {
  const db = new Db();
  expire(
    db,
    process.env.POSEINTEL_ORG_ID ?? "",
    Number(process.env.RETENTION_DAYS),
    process.argv.includes("--apply"),
  )
    .then((result) => console.info(JSON.stringify(result)))
    .catch(() => {
      console.error(
        "Retention failed. Verify tenant, retention days and database.",
      );
      process.exitCode = 1;
    })
    .finally(() => db.$disconnect());
}
