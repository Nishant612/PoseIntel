import "reflect-metadata";
import { plainToInstance } from "class-transformer";
import { validateOrReject } from "class-validator";
import { Db } from "./db";
import { hash } from "./auth";
import { Register } from "./dto";

// Create once. A restart must never reset a password or elevate a viewer.
export async function ensureAdmin(db: Db) {
  const email = process.env.ADMIN_EMAIL?.trim().toLowerCase();
  const password = process.env.ADMIN_PASSWORD;
  if (!password) return;
  const input = plainToInstance(Register, {
    email,
    password,
    organization: "PoseIntel",
  });
  await validateOrReject(input);
  const existing = await db.user.findUnique({
    where: { email: input.email },
    select: { role: true },
  });
  if (existing) {
    if (existing.role !== "ADMIN") throw Error("Email belongs to a viewer");
    return "Administrator exists. Password unchanged.";
  }
  const passwordHash = await hash(input.password);
  await db.organization.create({
    data: {
      name: input.organization,
      users: { create: { email: input.email, role: "ADMIN", passwordHash } },
    },
  });
  return "Administrator created.";
}
if (require.main === module) {
  const db = new Db();
  ensureAdmin(db)
    .then((message) => {
      if (!message) throw Error();
      console.log(message);
    })
    .catch(() => {
      console.error(
        "Check database, admin email and password length (12–128).",
      );
      process.exitCode = 1;
    })
    .finally(() => db.$disconnect());
}
