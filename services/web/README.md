# VisionGuard web

The React dashboard displays live cameras, analytics controls, zones, and
violation history with evidence. It uses REST and WebSocket connections to
the VisionGuard API.

With Node.js 22 and the API running on port 8080, start Vite from this
directory. It proxies `/api` and `/ws` to the API.

```sh
npm ci
npm run dev
```

Set `VITE_API_URL` in the shell or in this directory's `.env` to override the
REST base at build time. The default is `/api/v1`. The previous environment
name `VITE_API_BASE_URL` also works. WebSockets use the browser origin, so
keep a `/ws/` proxy on that origin if the REST API is hosted elsewhere.
The Compose image uses Nginx and the default same-origin paths.
[Configuration example](../../.env.example)

CI validates the dashboard with lint and a production build.

```sh
npm run lint
npm run build
```
