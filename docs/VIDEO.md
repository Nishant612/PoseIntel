# Concurrent video | local operator guide

Use one FastAPI process on loopback. The stream endpoints use the trusted inference service key. They are separate from NestJS user JWTs. No browser or untrusted client should receive this key. NestJS camera records remain inventory. Use their source aliases as keys in the local configuration.

## Two-file demonstration

From SQ in PowerShell, activate the Python environment described in [API setup](API.md). The following command generates a temporary key and passes it to a local child process. Keep this terminal open.

```powershell
Set-Location 'Posture Detection'
python -m pip install -r requirements-dev.txt
$env:POSEINTEL_SOURCES = (Resolve-Path cameras.example.json).Path
$env:INFERENCE_KEY = node -p "require('crypto').randomBytes(32).toString('hex')"
$headers = @{'X-Inference-Key'=$env:INFERENCE_KEY}
$base = 'http://127.0.0.1:8000/v1/streams'
$server = Start-Job -ArgumentList (Get-Location).Path,(Get-Command python).Source,$env:POSEINTEL_SOURCES,$env:INFERENCE_KEY -ScriptBlock {
    param($cwd,$exe,$sources,$key)
    Set-Location $cwd
    $env:POSEINTEL_SOURCES = $sources
    $env:INFERENCE_KEY = $key
    & $exe -B -m uvicorn service:app --host 127.0.0.1 --port 8000
}
```

Wait for GET /health to return ok. Run the control commands together because the example clip lasts about 12 seconds. The first start loads both models.

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health
Invoke-RestMethod "$base/north/start" -Method Post -Headers $headers
Invoke-RestMethod "$base/south/start" -Method Post -Headers $headers
Start-Sleep -Seconds 2
Invoke-RestMethod "$base/north/pause" -Method Post -Headers $headers
Invoke-RestMethod "$base/south" -Headers $headers
Invoke-RestMethod "$base/north/resume" -Method Post -Headers $headers
Start-Sleep -Seconds 2
Invoke-RestMethod "$base/north" -Headers $headers
Invoke-RestMethod "$base/north/stop" -Method Post -Headers $headers
Invoke-RestMethod "$base/south/stop" -Method Post -Headers $headers
Stop-Job $server
Receive-Job $server
```

For normal operation use the foreground Uvicorn command in [API.md](API.md) with POSEINTEL_SOURCES set. Ctrl+C invokes lifespan cleanup. Do not use multiple Uvicorn workers. Each process would own independent camera state.

## Source mapping

The example starts no cameras automatically. No mapping means all aliases are unknown. Set POSEINTEL_SOURCES before startup to a private JSON file outside synced folders for real sources. Use only authorized inputs. A configuration can mix the following entries.

```json
{
  "desk": {"kind":"WEBCAM","target":0},
  "lab": {"kind":"RTSP","target":"rtsp://192.0.2.10:554/live","retries":4},
  "replay": {"kind":"FILE","target":"sample.mp4","capacity":1,"stride":8,"max_age_ms":500}
}
```

FILE paths are relative to the mapping file. Use a nonnegative device index for WEBCAM. RTSP requires an exact numeric host in POSEINTEL_RTSP_HOSTS, such as 192.0.2.10 for this example. Embedded credentials and DNS names are rejected. See [source policy](RELIABILITY.md). Requests select aliases only. No feeds or credentials are returned. Reconfigure by restarting the service.

Up to eight aliases are accepted. Default stride 2 samples frames 2, 4, 6 and so on. Set 1–1000. Queue capacity defaults to 3 frames and supports 1–32. Age at inference start defaults to 500 ms and supports 1–60000. Live reconnects default to 5 consecutive retries and support 0–20. The backoff ceiling starts at 250 ms and doubles to 4 s. Each delay is sampled between half that ceiling and the ceiling. A successful read resets it. OpenCV FFmpeg open and read timeouts are 3 s each. Native webcam drivers may block beyond the 10 s join deadline.

## REST contract

- GET /v1/streams/{alias} returns idle before start. Active or completed sessions report state, error type, received, sampled, processed, overflow, expired, discarded, reconnects, depth, peak_depth and latest.
- POST /v1/streams/{alias}/{action} accepts start, pause, resume and stop without a body. Start returns before the first decoded frame. Poll status for running, reconnecting, draining, ended or failed. Restart after termination creates fresh counters and smoothing.
- All use X-Inference-Key. Missing or invalid key returns 401 when configured. Unknown alias returns 404, invalid transition 409, unknown action 422, missing service key or unavailable camera engine 503. Async capture errors appear in status.
- latest contains sequence, latency_ms and estimates with slot, numeric label, confidence and box. Label IDs are defined by config.LABEL_NAMES. Slots are detection order within a session and can switch people. No raw frames, history or mental-state conclusions are provided.
- Pause clears queued and pending results. Files stop advancing after the current read. Live inputs drain and ignore frames while paused. Resume resets smoothing. Stop cancels pending frames. Normal file EOF drains eligible samples. Overflow evicts the oldest queued sample. Expired counts samples too old when inference could begin. Discarded counts invalidated samples. Sampling skips are separate.

## Verification

From Posture Detection run

```powershell
python -B -m pytest -q -p no:cacheprovider
python -B benchmark_streams.py replay.json
python -B benchmark_streams.py light.json --counts 2 --stride 8 --capacity 1
```

[Measured results](BENCHMARKS.md) include raw sequence traces. For hardware validation, start a configured webcam, observe increasing sequence numbers, pause, resume, unplug and reconnect within the retry window, then stop and confirm the device is released.
