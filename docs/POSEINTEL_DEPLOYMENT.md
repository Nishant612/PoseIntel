# PoseIntel cloud deployment

This deployment uses Vercel for the Next.js interface and Render for the
NestJS API, Python model worker and PostgreSQL database. Browser video frames
are sent to the API over WebSockets for inference. Session analytics are stored
in PostgreSQL. Source video is not stored by the monitoring workflow.

## 1. Prepare the repository

Push the SQ repository to a Git provider supported by Render and Vercel.
The repository root must contain `render.yaml`, `Dockerfile.cloud`,
`Dockerfile.cloud.dockerignore`, `backend/`, `dashboard/` and
`Posture Detection/`. Confirm these model files are present in the checkout
available to the cloud build.

- `Posture Detection/yolov8n-pose.pt`
- `Posture Detection/models/posture_classifier.pth`

The Docker build needs the actual files. If using Git LFS, confirm the build
receives the weights rather than pointer files. Keep credentials out of Git.

## 2. Deploy the API and database on Render

1. In Render, choose **New → Blueprint** and connect the repository.
2. Select the branch containing `render.yaml` and review the proposed resources.
3. Supply `ADMIN_EMAIL`, `ADMIN_PASSWORD` and `WEB_ORIGIN` when prompted.
   Use a unique password of 12–128 characters. Set WEB_ORIGIN to the eventual
   Vercel production URL, or update it after deploying the frontend.
4. Apply the Blueprint. It creates a Docker web service and managed PostgreSQL.
   The database URL and JWT secret are supplied by Render.
5. Wait for the service to become healthy. The container runs Prisma migrations
   before starting the API. Check the service logs if startup fails.
6. Copy the API HTTPS address, for example
   `https://poseintel-api.onrender.com`. Open `/health/ready` on that address
   to confirm the database connection.

The Blueprint selects one 2 CPU / 4 GB API instance and one live session at a time
as a starting point. These resources incur cloud charges. Adjust the plan after
measuring representative workloads. Keep one API instance because it owns
the live model workers and session checkpoints.

## 3. Deploy the interface on Vercel

1. In Vercel, import the same repository as a new project.
2. Set **Root Directory** to `dashboard` and select the Next.js framework.
3. Add these environment variables for Production, replacing the API hostname.

   | Variable | Example |
   | --- | --- |
   | `API_ORIGIN` | `https://poseintel-api.onrender.com` |
   | `NEXT_PUBLIC_WS_URL` | `wss://poseintel-api.onrender.com/live` |

4. Deploy the project. Copy its production HTTPS URL.
5. In Render, set `WEB_ORIGIN` to that exact URL without a trailing slash and
   redeploy the API. For a custom domain, use the custom HTTPS origin.
6. If either Vercel variable changes, redeploy Vercel so the build uses the
   updated value.

REST requests use the Next.js rewrite to the API. Live monitoring connects
directly to Render through the public `wss://` endpoint.

## 4. Verify the hosted application

1. Open the Vercel URL and sign in with the administrator credentials.
2. Open Live monitoring, choose an authorized video or allow webcam access.
3. Start monitoring and wait for the first model prediction. Initial loading
   can take time on CPU. Confirm the video, boxes, joints and labels appear.
4. Stop and save. Check the numbers-only Dashboard, Analytics and Sessions.
5. Export a CSV and PDF from Reports. Compare two sessions when available.

Webcam access requires HTTPS and browser permission. Use consented classroom
footage. Counts are person-frame detections, and geometry-based labels cannot
establish attention, intent or identity.

## Troubleshooting

- **Build cannot find weights** — verify both model files are available to the
  cloud checkout and included in the Docker build context.
- **API fails to start** — inspect Render logs for migration, database or
  administrator configuration errors.
- **Login or REST fails** — confirm API_ORIGIN points to the HTTPS API address
  and redeploy Vercel.
- **Live connection fails** — confirm NEXT_PUBLIC_WS_URL uses `wss://` and
  ends in `/live`. Redeploy Vercel after changing it.
- **Worker stops or runs out of memory** — inspect Render resource usage and
  logs. Increase instance memory or keep MAX_LIVE_SESSIONS at one.
- **No detections** — check lighting, visibility and the existing model thresholds.

## Platform references

- [Render Blueprints](https://render.com/docs/infrastructure-as-code)
- [Render WebSockets](https://render.com/docs/websocket)
- [Vercel Next.js](https://vercel.com/docs/frameworks/full-stack/nextjs)
- [Vercel environment variables](https://vercel.com/docs/environment-variables/managing-environment-variables)
