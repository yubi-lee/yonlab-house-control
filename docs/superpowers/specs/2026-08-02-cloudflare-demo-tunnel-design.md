# Cloudflare Demo Tunnel Design

## Goal

Expose the local YOnLab House Control MVP through `https://demo.yonlab.ai` for proposal demonstrations and browser-based screen capture, without changing the existing `https://www.yonlab.ai` site.

## Approved scope

- Origin application: the existing Python MVP on `127.0.0.1:8080`.
- Edge connector: Cloudflare Tunnel running on the same Windows PC as the MVP.
- Tunnel management: Cloudflare Dashboard-managed tunnel and Windows service token.
- Public route: `demo.yonlab.ai` to `http://127.0.0.1:8080`.
- Runtime purpose: temporary/public demonstrator and screen capture only.
- Data boundary: seeded demo data only; no customer, production, payment, location, or real device data.
- Existing site: `www.yonlab.ai` remains untouched.

## Alternatives considered

1. Quick Tunnel (`cloudflared tunnel --url http://localhost:8080`): fastest, but produces a temporary random hostname and cannot provide the agreed `demo.yonlab.ai` address.
2. Dashboard-managed named Tunnel: selected. It avoids storing credentials in the project, provides the requested stable hostname, and can run as a Windows service.
3. Render/Azure/Oracle deployment: deferred. These introduce a second server/runtime and persistent-data concerns that are unnecessary for the current capture objective.

## Architecture

```text
Browser / Cloud Browser
        |
        | HTTPS demo.yonlab.ai
        v
Cloudflare edge + DNS + Tunnel
        |
        | outbound connector from Windows
        v
cloudflared Windows service
        |
        | http://127.0.0.1:8080
        v
YOnLab House Control Python MVP + SQLite demo database
```

The origin remains bound to loopback. `cloudflared` makes the outbound connection to Cloudflare, so no inbound firewall rule or router port-forwarding is required. Cloudflare's published application route maps the public hostname to the local service.

## Security and operational boundary

- Do not commit or paste the Cloudflare service token into project files or chat.
- Use only seeded demonstrator data; the current role selector is not real authentication.
- Treat the public URL as a proposal/demo endpoint, not a production service.
- Stop the local MVP or Cloudflare service after the capture session when the URL is no longer needed.
- If the demo later becomes persistent or contains sensitive data, add Cloudflare Access, real authentication, production storage, audit retention, and a separate deployment environment before exposure.

## Failure behavior

- If the MVP is stopped, Cloudflare may still show the hostname but the origin will be unavailable; restart the MVP first.
- If `cloudflared` is stopped, the DNS hostname remains but the route is unavailable; restart the Windows service.
- The existing `/api/health` endpoint is the verification target.
- A `404` from the route generally indicates a hostname/route mismatch; a Cloudflare origin error generally indicates that the local MVP or connector is not running.

## Verification

1. Local: `http://127.0.0.1:8080/api/health` returns JSON with `status: ok`.
2. Public: `https://demo.yonlab.ai/api/health` returns the same service health JSON.
3. Public UI: `https://demo.yonlab.ai/` renders the integrated dashboard.
4. Existing site: `https://www.yonlab.ai/` remains the original site.
5. The route is reachable from a separate browser session, not only from the Windows origin machine.
