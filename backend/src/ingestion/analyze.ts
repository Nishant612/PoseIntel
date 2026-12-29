import { execFile } from "node:child_process";
import { promisify } from "node:util";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { mkdtemp, rm } from "node:fs/promises";
import { Video } from "@prisma/client";
import { z } from "zod";
import { verifiedStream } from "./integrity";
import { Storage } from "./storage";

const result = z.object({
  frames: z.number().int().positive(),
  samples: z.number().int().positive(),
  width: z.number().positive(),
  height: z.number().positive(),
  step: z.number().int().positive(),
  timeline: z.array(
    z.tuple([
      z.number(),
      z.array(
        z.tuple([
          z.number(),
          z.string(),
          z.number().min(0).max(1),
          z.number(),
          z.number(),
          z.number(),
          z.number(),
        ]),
      ),
    ]),
  ),
  counts: z.record(z.string(), z.number().int().nonnegative()),
});
export async function analyze(storage: Storage, v: Video) {
  const dir = await mkdtemp(join(tmpdir(), "poseintel-"));
  try {
    const file = join(dir, "recording.mp4");
    await verifiedStream(storage, v, file);
    // CPU inference runs outside the HTTP event loop, with no AWS or database secrets.
    const {
      PATH,
      SystemRoot,
      TEMP,
      TMP,
      HOME,
      USERPROFILE,
      APPDATA,
      LOCALAPPDATA,
    } = process.env;
    const { stdout } = await promisify(execFile)(
      process.env.PYTHON || "python",
      ["-B", "analyze.py", file, "--playback"],
      {
        cwd: process.env.MODEL_DIR || resolve("../Posture Detection"),
        timeout: 3600000,
        maxBuffer: 4 * 1024 * 1024,
        windowsHide: true,
        killSignal: "SIGKILL",
        env: {
          PATH,
          SystemRoot,
          TEMP,
          TMP,
          HOME,
          USERPROFILE,
          APPDATA,
          LOCALAPPDATA,
          OPENCV_FFMPEG_CAPTURE_OPTIONS: "protocol_whitelist;file",
          YOLO_CONFIG_DIR: dir,
          OMP_NUM_THREADS: "2",
          YOLO_OFFLINE: "true",
        },
      },
    );
    return result.parse(JSON.parse(stdout));
  } finally {
    await rm(dir, { recursive: true, force: true, maxRetries: 3 });
  }
}
