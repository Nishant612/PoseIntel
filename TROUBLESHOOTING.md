# PoseIntel operator troubleshooting

Open **Video library → Details**. Note the last activity, time, upload state, integrity state and analysis state. Share only a redacted video ID and error category. Never share browser network exports, bearer tokens, presigned links, recordings or environment files.

| Problem | Possible cause | How to diagnose | How to resolve |
|---|---|---|---|
| Sign-in fails | Wrong credentials, expired session or incorrect API origin | Check the backend `/health/ready` and whether login returns 401 or 404. | Sign in again. Check the bootstrap email. Set Vercel `API_ORIGIN` to the backend origin only and rebuild. |
| Registration returns 403 | Private mode closes public registration | Check that PRIVATE_DEMO is set or a bucket is configured. | Use the one-time local bootstrap from the README or ask the existing administrator for access. Keep public registration closed. |
| Upload is rejected immediately | Wrong extension, type, header or size | Compare the file with the displayed MP4 limit. Try an authorized known-good MP4. | Export to MP4 using a supported codec. Renaming an extension is insufficient. Review backend size settings. |
| Upload stopped after a disconnect | The browser exhausted its retries or closed | Check the progress and last activity. A row can still say uploading if the browser could not report failure. | Reconnect, sign in and choose Resume. Select the exact original file. Existing parts are reconciled. |
| A restarted upload begins at zero | Multipart session expired or was removed | Check the bucket lifecycle policy and recording age. | Allow the fresh upload to finish. Avoid deleting unfinished records if you want to resume them. |
| Storage rejected a part | Wrong region, access key, permissions or expired signature | Check whether presign succeeded and the PUT returned 403. Confirm system clock and bucket region. | Rotate invalid keys, update backend secrets, restart when idle and resume. Avoid altering signed headers or URL parameters. |
| Browser reports CORS or missing ETag | Wrong origin, PUT disallowed or ETag hidden | Compare the browser origin including scheme and port with S3 CORS. Check whether PUT succeeded but ETag was unreadable. | Allow the exact frontend origin, PUT and expose ETag. `localhost` differs from `127.0.0.1`. Nest CORS cannot fix S3 CORS. |
| Duplicate warning | Another row already has the digest | Search by original name or check recent recordings and their SHA-256 in Details. | Open or resume the first row. Rename alone will not create a second upload. |
| Transfer reaches 100% but is not verified | S3 completion or the independent download is pending | Check the timeline and refresh. A large recording requires a complete read. | Wait for verification. For a read error check GetObject, region and connectivity, then retry from the library. |
| Integrity failed | Wrong length, MP4 signature or digest | Compare the Details digest with `Get-FileHash -Algorithm SHA256 -LiteralPath .\clip.mp4`. | Reselect the same intact original for retry. If the local file itself changed, upload the corrected file separately. Never bypass verification. |
| Database unavailable | URI, DNS, password, network, connection capacity or paused project | Compare `/health/live` and `/health/ready`. Check the Supabase project and Prisma migration status. | Restore service, use the owner connection, encode special password characters, check TLS and use the session pooler if IPv4 is needed. Restart the backend once connectivity returns. |
| Analysis unavailable or conflict | Upload unverified, another job running or job already done | Look at Integrity, Processing jobs and the record's results. | Wait for verification or the other job. Open existing results when done. Retry failed processing without uploading again. |
| Processing fails | Missing weights, unsupported codec, unreadable frames, oversized video or wrong interpreter | Run the offline sample command in README. Check the backend working directory and model paths. | Restore real weights, install CPU dependencies and check PYTHON. Try a smaller H.264 MP4 with at least two frames. |
| Service restarts during analysis | Memory exhaustion, scratch disk shortage, timeout or deployment | Check host restart events, memory, disk space and job timestamps. | Test a smaller file. Reduce MAX_VIDEO_MB or increase host resources. Keep a single backend instance. Retry after restart. |
| Delete remains pending | Storage or database failure between operations | Check for DELETING and the API error. | Restore permissions and connectivity and retry Delete. Never manually delete database rows before checking storage. |
| Deployment fails | Incorrect build root, unresolved weights, missing secrets or migrations | Read the first build error, then health checks. Check both model files are real binaries. | Use the repository root for Dockerfile.ingestion, dashboard for Vercel, run migrations and rebuild after changing API_ORIGIN. |
| Dashboard appears stale | Hidden tab, idle polling, filtered list or session expiry | Bring the tab forward and clear filters. | Click Refresh or sign in again. An idle tab will not discover another operator's new work until refreshed. |

## Manual cloud check

Use a disposable private test bucket and test database, an authorized MP4 larger than 30 MiB and a second administrator in a different organization. Storage requests and hosting can cost money.

1. Confirm `/health/live` and `/health/ready` return HTTP 200. Verify an unauthenticated GET to `/v1/videos` returns 401 and anonymous bucket reads are denied.
2. Sign in. Register a mobile camera. Confirm No activity, then edit its location. Drop the MP4 and select that device.
3. In the browser network panel confirm video PUTs go to the bucket and no more than three are in flight. Never copy or share full signed URLs.
4. Throttle the connection. Cancel after at least one part, reload and sign in. Select Resume. Try different bytes and confirm rejection. Then choose the original and confirm already stored parts are skipped.
5. Interrupt the network during a part. Look for delays near 2, 4 and 8 seconds. Restore connectivity and retry manually if needed. Inspect the activity list and the updated progress.
6. After verification compare the displayed digest with a local SHA-256. Confirm device activity, file size, UTC chart and success rate. Try uploading the same bytes under a different name. Expect a conflict.
7. Click Analyze video. Confirm another request cannot start a duplicate analysis. Open results, review counts and compare with the offline runner using the same recording and versions.
8. With an independent test recording restart the backend during processing. Confirm a manual retry is offered. Check another organization cannot read the record, sign parts or change the device.
9. Archive the device. Verify historical links remain. Delete test recordings through the UI, confirm bucket and database cleanup and check the incomplete-upload lifecycle rule.
10. Run integrity corruption and dependency outage cases through the included mocks. Do not damage shared recordings or disable a production database to test errors.

## Validation boundaries

The automated checks exercise PostgreSQL locally, SDK signing offline, browser requests with fixtures and the original Python model locally. The checklist above remains necessary before claiming a deployed end-to-end result.
