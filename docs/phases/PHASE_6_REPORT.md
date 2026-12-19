# Phase 6 | Operations dashboard

See the [dashboard runbook](../../dashboard/README.md) for setup and manual acceptance.

- Node 24.19.0, Next.js 16, TypeScript, Tailwind and Recharts. Production webpack build and type checks passed in staging. Next ignored an unrelated home directory lockfile.
- Chrome Playwright passed 2/2 in 21.8 seconds against intercepted API fixtures at 390 and 1366 pixels. Checked login, bearer forwarding from browser, all views, camera matching, chart rendering, page width, empty alerts, 503 warning, automatic recovery and 401 logout. Initial text locator also selected hidden chart measurement text. Scoped it to the table cell and reran both.
- From Posture Detection, python -B -m pytest -q returned 29 passed, one opt-in Redis lease test skipped and 37 warnings in 23.89 seconds. Initial collection lacked redis. Retested with redis 6.4.0 on temporary PYTHONPATH.
- Docker Desktop engine unavailable. Real Nest login, tenant data, proxy integration, physical camera and local clip playback remain unverified. No live frame feed is exposed. Previews join recent metadata and support independent browser-local clips. Refresh uses polling. Inventory and analytics are bounded to 100 records per resource per page. No backend or model changes.
