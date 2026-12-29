import {
  BadRequestException,
  ConflictException,
  NotFoundException,
} from "@nestjs/common";
import { GridFSBucket, MongoClient, Binary } from "mongodb";
import { createHash, randomUUID } from "node:crypto";
import { Readable } from "node:stream";
import { pipeline } from "node:stream/promises";
import { Video } from "@prisma/client";
import { bytes, Part } from "./config";

type Chunk = {
  _id: string;
  session: string;
  number: number;
  etag: string;
  data: Binary;
};
export class Grid {
  private client: MongoClient;
  constructor(uri: string) {
    this.client = new MongoClient(uri, {
      serverSelectionTimeoutMS: 4000,
      maxPoolSize: 5,
    });
  }
  private get bucket() {
    return new GridFSBucket(this.client.db());
  }
  private get parts() {
    return this.client.db().collection<Chunk>("pendingParts");
  }
  async init() {
    await this.client
      .db()
      .collection("fs.files")
      .createIndex({ filename: 1 }, { unique: true });
    await this.parts.createIndex({ session: 1, number: 1 });
  }
  close() {
    return this.client.close();
  }
  create() {
    return randomUUID();
  }
  // Stage at most one bounded browser part per request. Only the finalized MP4 lives in GridFS.
  async put(v: Video, number: number, body: Readable) {
    const expected = bytes(v, number);
    if (expected > 12 * 1024 ** 2)
      throw new BadRequestException("Use PART_MB <= 12 for MongoDB");
    const data = Buffer.alloc(expected);
    let position = 0;
    for await (const piece of body) {
      if (position + piece.length > expected)
        throw new BadRequestException("Part too large");
      piece.copy(data, position);
      position += piece.length;
    }
    if (position !== expected) throw new BadRequestException("Incomplete part");
    const etag = createHash("sha256").update(data).digest("hex");
    const session = v.multipart!,
      _id = session + ":" + number;
    await this.parts.replaceOne(
      { _id },
      { session, number, etag, data: new Binary(data) },
      { upsert: true },
    );
    return etag;
  }
  async file(key: string) {
    return this.bucket.find({ filename: key }).limit(1).next();
  }
  async list(v: Video): Promise<Part[] | "stored"> {
    if (await this.file(v.key)) return "stored";
    return this.parts
      .find({ session: v.multipart! })
      .sort({ number: 1 })
      .project<Part>({ _id: 0, number: 1, etag: 1 })
      .toArray();
  }
  async complete(v: Video, parts: Part[]) {
    const collection = this.parts;
    async function* chunks() {
      for (const p of parts) {
        const chunk = await collection.findOne({
          _id: v.multipart + ":" + p.number,
          etag: p.etag,
        });
        if (!chunk)
          throw new ConflictException("Part changed. Resume and try again.");
        yield chunk.data.buffer;
      }
    }
    const output = this.bucket.openUploadStream(v.key);
    try {
      await pipeline(Readable.from(chunks()), output);
    } catch (e) {
      await output.abort().catch(() => {});
      throw e;
    }
    await collection.deleteMany({ session: v.multipart! });
  }
  async read(v: Video, start = 0, end = v.size) {
    const file = await this.file(v.key);
    if (!file) throw new NotFoundException("Local recording missing");
    return {
      ContentLength: file.length,
      Body: this.bucket.openDownloadStream(file._id, { start, end }),
    };
  }
  async remove(v: Video) {
    const file = await this.file(v.key);
    if (file) await this.bucket.delete(file._id);
    if (v.multipart) await this.parts.deleteMany({ session: v.multipart });
  }
}
