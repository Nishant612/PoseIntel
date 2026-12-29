import { BadRequestException, ConflictException } from "@nestjs/common";
import { Video } from "@prisma/client";
import {
  IsIn,
  IsInt,
  IsOptional,
  IsString,
  IsUUID,
  Length,
  Matches,
  Max,
  Min,
} from "class-validator";
import { Name } from "../dto";

const MiB = 1024 ** 2;
function setting(key: string, fallback: number, min: number, max: number) {
  const value = Number(process.env[key] ?? fallback);
  if (!Number.isInteger(value) || value < min || value > max)
    throw Error("Invalid " + key);
  return value;
}
export const limits = {
  maxBytes: setting("MAX_VIDEO_MB", 2048, 1, 1048576) * MiB,
  chunk: setting("PART_MB", 10, 5, 128) * MiB,
};
if (process.env.MONGODB_URI && limits.chunk > 12 * MiB)
  throw Error("GridFS staging requires PART_MB between 5 and 12");
if (limits.maxBytes > 10000 * limits.chunk)
  throw Error("Increase PART_MB or lower MAX_VIDEO_MB");
export class Identity {
  @Matches(/^[a-f0-9]{64}$/) sha256!: string;
  @IsInt() @Min(12) @Max(limits.maxBytes) size!: number;
}
export class Start extends Identity {
  @IsOptional() @IsUUID() requestId?: string;
  @Matches(/^.{1,175}\.mp4$/i) filename!: string;
  @IsIn(["video/mp4", ""]) mime!: string;
  @IsOptional() @IsUUID() deviceId?: string;
}
export class PartNumber {
  @IsInt() @Min(1) @Max(10000) number!: number;
}
export class Part extends PartNumber {
  @IsString() @Length(1, 160) etag!: string;
}
export class Inventory extends Name {
  @IsIn(["Webcam", "Mobile camera", "External camera", "Other"]) type!: string;
  @IsString() @Length(0, 120) location!: string;
  @IsString() @Length(0, 64) firmware!: string;
}
export class Stop {
  @IsIn(["PAUSED", "FAILED", "RETRY"]) reason!: "PAUSED" | "FAILED" | "RETRY";
}
export const count = (v: Video) => Math.ceil(v.size / v.chunk);
export function bytes(v: Video, n: number) {
  if (n < 1 || n > count(v))
    throw new BadRequestException("Invalid part number");
  return Math.min(v.chunk, v.size - (n - 1) * v.chunk);
}
export function checkOpen(v: Video) {
  if (v.status !== "UPLOADING" || !v.multipart)
    throw new ConflictException("Refresh the video and resume first.");
}
export const history = (message: string) => ({ create: { message } });
