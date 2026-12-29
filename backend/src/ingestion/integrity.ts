import { createHash } from "node:crypto";
import { createWriteStream } from "node:fs";
import { Writable, Transform, Readable } from "node:stream";
import { pipeline } from "node:stream/promises";
import { Video } from "@prisma/client";
import { Storage } from "./storage";

export class Corrupt extends Error {}
// ETags identify multipart parts. Only the raw, ordered object bytes enter SHA-256.
export async function verifiedStream(
  storage: Storage,
  v: Video,
  path?: string,
) {
  const object = await storage.read(v);
  const body = object.Body as Readable;
  if (object.ContentLength !== v.size) {
    body.destroy();
    throw new Corrupt();
  }
  const hash = createHash("sha256");
  let total = 0;
  let header = Buffer.alloc(0);
  const inspect = new Transform({
    transform(chunk: Buffer, _, next) {
      total += chunk.length;
      if (total > v.size) return next(new Corrupt());
      if (header.length < 12)
        header = Buffer.concat([header, chunk.subarray(0, 12 - header.length)]);
      hash.update(chunk);
      next(null, chunk);
    },
  });
  const output = path
    ? createWriteStream(path, { flags: "wx", mode: 0o600 })
    : new Writable({
        write(_, __, next) {
          next();
        },
      });
  await pipeline(body, inspect, output);
  if (
    total !== v.size ||
    hash.digest("hex") !== v.sha256 ||
    header.toString("ascii", 4, 8) !== "ftyp"
  )
    throw new Corrupt();
}
