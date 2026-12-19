# PoseIntel dashboard

Start PostgreSQL and the NestJS API using ../docs/API.md. Register a user there if needed. Leave Nest on 127.0.0.1 port 3000. In a second PowerShell window from SQ run

```powershell
Set-Location dashboard
npm.cmd ci
npm.cmd run build
npm.cmd start
```

Open http://127.0.0.1:3001 and sign in. For development use npm.cmd run dev instead of build and start. To run the fixture tests, stop the UI server after building and run npm.cmd test with Chrome installed.

The loopback Next.js server forwards /api to the local Nest /v1 routes. Credentials go to the existing login endpoint. The browser holds the JWT in memory until sign-out, expiry or reload. Nest controls organization membership. The dashboard only reads operational records. Settings apply for this login.

Overview and Analytics use the latest 100 records per resource. Counts marked + may have additional pages. Search filters raw fields on the current page. Hover shortened identifiers for the full value. Workers show registered capacity, not heartbeat health. Sessions without an end time show Open.

Previews match the most recent sessions and events by ID. A missing match can mean older history lies outside that window. Select a browser-compatible video for independent local playback. No upload, source alias resolution or live video transport occurs. Labels are model observations and cannot establish attention or intent.

Polling defaults to 15 seconds after each refresh. Failures keep the last complete snapshot with a warning and retry control. HTTP 401 clears the dashboard. For a manual integration check, compare a known organization's records against Swagger, stop and restart Nest with the same signing key and verify recovery. Sign out before switching users.
