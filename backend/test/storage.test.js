const { Storage } = require("../dist/ingestion/storage");
const size = 10 * 1024 ** 2;
const video = {
  key: "videos/test/sample.mp4",
  multipart: "session",
  chunk: size,
  size: size + 42,
};
beforeAll(() => {
  process.env.S3_BUCKET = "private-fixture";
  process.env.AWS_REGION = "us-east-1";
  process.env.AWS_ACCESS_KEY_ID = "fixture";
  process.env.AWS_SECRET_ACCESS_KEY = "fixture";
});
test("offline SDK signs content length, part, upload and expiry with no secret in the URL", async () => {
  const storage = new Storage();
  const url = new URL(await storage.sign(video, 2));
  expect(url.searchParams.get("partNumber")).toBe("2");
  expect(url.searchParams.get("uploadId")).toBe("session");
  expect(url.searchParams.get("X-Amz-Expires")).toBe("600");
  expect(url.searchParams.get("X-Amz-SignedHeaders")).toContain(
    "content-length",
  );
  expect(() => storage.sign(video, 3)).toThrow("Invalid part number");
});
test("S3 pagination, final short part and missing session reconciliation", async () => {
  const storage = new Storage();
  const send = jest.spyOn(storage.client, "send");
  send.mockResolvedValueOnce({
    Parts: [{ PartNumber: 1, Size: size, ETag: "a" }],
    IsTruncated: true,
    NextPartNumberMarker: "1",
  });
  send.mockResolvedValueOnce({
    Parts: [{ PartNumber: 2, Size: 42, ETag: "b" }],
  });
  expect(await storage.list(video)).toEqual([
    { number: 1, etag: "a" },
    { number: 2, etag: "b" },
  ]);
  expect(send.mock.calls[1][0].input.PartNumberMarker).toBe("1");
  for (const exists of [true, false]) {
    send.mockRejectedValueOnce(
      Object.assign(Error("gone"), { name: "NoSuchUpload" }),
    );
    send.mockResolvedValueOnce({
      Contents: exists ? [{ Key: video.key }] : [],
    });
    expect(await storage.list(video)).toBe(exists ? "stored" : "expired");
  }
  send.mockResolvedValueOnce({
    Parts: [{ PartNumber: 1, Size: 1, ETag: "wrong" }],
  });
  await expect(storage.list(video)).rejects.toThrow("Wrong part size");
});
