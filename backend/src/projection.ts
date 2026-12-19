import { isDeepStrictEqual } from "node:util";
import { z } from "zod";
import { Db } from "./db";

const uuid = z.string().uuid();
const base = z
  .object({
    v: z.literal(1),
    traceparent: z
      .string()
      .regex(/^00-[0-9a-f]{32}-[0-9a-f]{16}-[0-9a-f]{2}$/)
      .optional(),
    id: uuid,
    at: z.string().datetime({ offset: true }),
    orgId: uuid,
    workerId: uuid,
  })
  .strict();
const source = base.extend({
  alias: z.string().regex(/^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,79}$/),
  sessionId: uuid,
  cameraId: uuid.optional(),
  fence: z.number().int().positive().optional(),
});
export const schema = z.discriminatedUnion("type", [
  base.extend({
    type: z.literal("worker"),
    state: z.enum(["online", "offline"]),
  }),
  source.extend({
    type: z.literal("camera"),
    state: z.enum([
      "opening",
      "running",
      "paused",
      "reconnecting",
      "stopped",
      "ended",
      "failed",
    ]),
  }),
  source.extend({
    type: z.literal("behavior"),
    sequence: z.number().int().positive().safe(),
    trackId: z.number().int().min(0).max(2147483647),
    label: z.enum(["attentive", "distracted", "hand_raising", "writing"]),
    confidence: z.number().min(0).max(1),
  }),
  source.extend({
    type: z.literal("alert"),
    behaviorId: uuid,
    message: z.string().min(1).max(500),
  }),
]);
export type Message = z.infer<typeof schema>;
export const groups = ["storage", "analytics", "alerts"] as const;
export type Group = (typeof groups)[number];

export async function project(db: Db, group: Group, m: Message) {
  if (group === "alerts" && m.type !== "alert") return;
  if (group === "analytics" && m.type !== "behavior") return;
  if (group === "storage" && m.type === "alert") return;
  const { id, orgId, workerId, type } = m;
  const occurredAt = new Date(m.at);
  await db.$transaction(async (tx) => {
    // Either behavior consumer may arrive first. The journal and base row commit together.
    const inserted = await tx.streamMessage.createMany({
      data: [{ id, orgId, type, occurredAt, payload: m }],
      skipDuplicates: true,
    });
    if (!inserted.count) {
      const stored = await tx.streamMessage.findUniqueOrThrow({
        where: { id },
      });
      if (
        stored.orgId === orgId &&
        isDeepStrictEqual(stored.payload, { expired: true })
      )
        return;
      if (!isDeepStrictEqual(stored.payload, m)) throw Error("UUID collision");
    } else {
      if (m.type === "worker") {
        await tx.worker.findFirstOrThrow({ where: { id: workerId, orgId } });
      } else {
        const session = await tx.session.findFirstOrThrow({
          include: { allocation: true, camera: true },
          where: {
            id: m.sessionId,
            orgId,
            workerId,
          },
        });
        if (session.allocation) {
          if (
            session.allocation.fence !== m.fence ||
            session.cameraId !== m.cameraId ||
            session.allocation.alias !== m.alias
          )
            throw Error("Allocation mismatch");
        } else if (
          m.fence !== undefined ||
          m.cameraId !== undefined ||
          session.camera.source !== m.alias
        )
          throw Error("Invalid manual session");
        if (m.type === "behavior") {
          const { sessionId, trackId, label, confidence } = m;
          await tx.behaviorEvent.create({
            data: {
              id,
              orgId,
              sessionId,
              trackId,
              label,
              confidence,
              createdAt: occurredAt,
            },
          });
        }
        if (m.type === "alert") {
          await tx.behaviorEvent.findFirstOrThrow({
            where: { id: m.behaviorId, orgId, sessionId: m.sessionId },
          });
          await tx.alert.create({
            data: {
              id,
              orgId,
              eventId: m.behaviorId,
              message: m.message,
              createdAt: occurredAt,
            },
          });
        }
      }
    }
    if (group === "analytics" && m.type === "behavior") {
      const changed = await tx.streamMessage.updateMany({
        where: { id, orgId, counted: false },
        data: { counted: true },
      });
      if (changed.count) {
        const label = m.label;
        await tx.behaviorCount.upsert({
          where: { orgId_label: { orgId, label } },
          create: { orgId, label, total: 1 },
          update: { total: { increment: 1 } },
        });
      }
    }
  });
}
