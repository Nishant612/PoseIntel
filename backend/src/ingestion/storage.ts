import {
  Injectable,
  ServiceUnavailableException,
  BadGatewayException,
  ConflictException,
} from "@nestjs/common";
import {
  S3Client,
  CreateMultipartUploadCommand,
  UploadPartCommand,
  ListPartsCommand,
  CompleteMultipartUploadCommand,
  AbortMultipartUploadCommand,
  DeleteObjectCommand,
  GetObjectCommand,
  ListObjectsV2Command,
} from "@aws-sdk/client-s3";
import { getSignedUrl } from "@aws-sdk/s3-request-presigner";
import { Grid } from "./grid";
import { createHmac, randomBytes } from "node:crypto";
import { Video } from "@prisma/client";
import { bytes, Part } from "./config";

function missing(e: unknown) {
  return (
    e instanceof Error &&
    ["NoSuchUpload", "NotFound", "NoSuchKey"].includes(e.name)
  );
}
async function request<T>(call: () => Promise<T>): Promise<T> {
  try {
    return await call();
  } catch (e) {
    const status = (e as { $metadata?: { httpStatusCode?: number } }).$metadata
      ?.httpStatusCode;
    if (status && status < 500 && ![408, 429].includes(status))
      throw new BadGatewayException(
        "Storage refused the request. Check permissions or resume.",
      );
    throw new ServiceUnavailableException("Storage unavailable. Try again.");
  }
}
@Injectable()
export class Storage {
  readonly grid = process.env.MONGODB_URI
    ? new Grid(process.env.MONGODB_URI)
    : undefined;
  private secret = randomBytes(32);
  async onModuleInit() {
    if (this.grid) await this.grid.init();
  }
  async onModuleDestroy() {
    await this.grid?.close();
    this.client.destroy();
  }
  signature(v: Video, n: number, expires: number) {
    return createHmac("sha256", this.secret)
      .update([v.id, v.orgId, v.multipart, n, expires].join("|"))
      .digest("hex");
  }
  private localUrl(v: Video, n = 0) {
    const expires = Date.now() + 900000;
    return (
      "http://127.0.0.1:" +
      (process.env.PORT || 3000) +
      "/v1/media/" +
      v.id +
      (n ? "/" + n : "") +
      "?expires=" +
      expires +
      "&sig=" +
      this.signature(v, n, expires)
    );
  }
  private client = new S3Client({
    region: process.env.AWS_REGION,
    requestChecksumCalculation: "WHEN_REQUIRED",
    maxAttempts: 1,
    requestHandler: { connectionTimeout: 5000, socketTimeout: 30000 },
  });
  private object(v: Video) {
    if (!process.env.S3_BUCKET || !process.env.AWS_REGION)
      throw new BadGatewayException("Storage is not configured.");
    return { Bucket: process.env.S3_BUCKET, Key: v.key };
  }
  private upload(v: Video) {
    return { ...this.object(v), UploadId: v.multipart! };
  }
  async create(v: Video) {
    if (this.grid) return this.grid.create();
    const object = this.object(v);
    const response = await request(() =>
      this.client.send(
        new CreateMultipartUploadCommand({
          ...object,
          ContentType: "video/mp4",
        }),
      ),
    );
    return response.UploadId!;
  }
  playback(v: Video) {
    if (this.grid) return this.localUrl(v);
    const command = new GetObjectCommand({
      ...this.object(v),
      ResponseContentType: "video/mp4",
      ResponseCacheControl: "private, no-store",
    });
    return request(() =>
      getSignedUrl(this.client, command, { expiresIn: 900 }),
    );
  }
  sign(v: Video, n: number) {
    if (this.grid) {
      bytes(v, n);
      return this.localUrl(v, n);
    }
    const command = new UploadPartCommand({
      ...this.upload(v),
      PartNumber: n,
      ContentLength: bytes(v, n),
    });
    return request(() =>
      getSignedUrl(this.client, command, {
        expiresIn: 600,
        signableHeaders: new Set(["content-length"]),
      }),
    );
  }
  // A lost completion response can leave an object but no multipart session.
  async list(v: Video): Promise<Part[] | "stored" | "expired"> {
    if (this.grid) return this.grid.list(v);
    const parts: Part[] = [];
    let marker: string | undefined;
    do {
      const page = await request(async () => {
        try {
          return await this.client.send(
            new ListPartsCommand({
              ...this.upload(v),
              PartNumberMarker: marker,
            }),
          );
        } catch (e) {
          if (!missing(e)) throw e;
        }
      });
      if (!page)
        return await request(async () => {
          const { Bucket, Key } = this.object(v);
          const listing = await this.client.send(
            new ListObjectsV2Command({ Bucket, Prefix: Key, MaxKeys: 1 }),
          );
          return listing.Contents?.[0]?.Key === Key
            ? ("stored" as const)
            : ("expired" as const);
        });
      for (const p of page.Parts ?? []) {
        if (p.Size !== bytes(v, p.PartNumber!) || !p.ETag)
          throw new ConflictException("Wrong part size. Delete and re-upload.");
        parts.push({ number: p.PartNumber!, etag: p.ETag });
      }
      marker = page.IsTruncated ? page.NextPartNumberMarker : undefined;
    } while (marker);
    return parts;
  }
  complete(v: Video, parts: Part[]) {
    if (this.grid) return this.grid.complete(v, parts);
    return request(() =>
      this.client.send(
        new CompleteMultipartUploadCommand({
          ...this.upload(v),
          MultipartUpload: {
            Parts: parts.map((p) => ({ PartNumber: p.number, ETag: p.etag })),
          },
        }),
      ),
    );
  }
  read(v: Video) {
    if (this.grid) return this.grid.read(v);
    return request(() =>
      this.client.send(new GetObjectCommand(this.object(v))),
    );
  }
  async remove(v: Video) {
    if (this.grid) return this.grid.remove(v);
    await request(async () => {
      if (v.multipart)
        try {
          await this.client.send(
            new AbortMultipartUploadCommand(this.upload(v)),
          );
        } catch (e) {
          if (!missing(e)) throw e;
        }
      await this.client.send(new DeleteObjectCommand(this.object(v)));
    });
  }
}
