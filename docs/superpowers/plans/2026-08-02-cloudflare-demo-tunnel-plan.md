# Cloudflare Demo Tunnel Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Prepare the YOnLab House Control MVP for a Cloudflare Dashboard-managed Tunnel at `demo.yonlab.ai` and provide a repeatable Windows start/stop workflow.

**Architecture:** Keep the Python MVP on `127.0.0.1:8080`. Cloudflare's Windows `cloudflared` service publishes `demo.yonlab.ai` to that loopback origin. The repository contains no Cloudflare token or credential file; account setup remains a user-authorized dashboard step.

**Tech Stack:** Python 3.11+, Windows PowerShell, Cloudflare Tunnel, Cloudflare DNS, existing standard-library HTTP server and SQLite demonstrator.

## Global Constraints

- Existing `www.yonlab.ai` must not be changed.
- The public route is for demo/screen-capture data only.
- The origin remains bound to `127.0.0.1`; do not change it to `0.0.0.0`.
- Never store a Cloudflare token, `cert.pem`, or tunnel credential JSON in the project.
- Do not claim the public URL is live until the user completes the Cloudflare account steps and a fresh HTTPS health check passes.

---

### Task 1: Add a Windows MVP launcher

**Files:**
- Create: `scripts/start_demo.ps1`
- Create: `scripts/stop_demo.ps1`

**Interfaces:**
- `start_demo.ps1 [-Port 8080] [-Foreground]` starts or reuses the local MVP and writes a PID file under `runtime/`.
- `stop_demo.ps1` stops the PID recorded by the launcher and leaves the database intact.

- [ ] **Step 1: Implement local health probing and process start.**

  The launcher must probe `http://127.0.0.1:$Port/api/health`, start `python run.py --host 127.0.0.1 --port $Port` only when no healthy process is present, wait up to 30 seconds, and fail with a clear message if health never becomes available.

- [ ] **Step 2: Implement safe stop behavior.**

  The stop script must read only `yonlab-house-control/runtime/house-control-demo.pid`, verify that the PID is an existing Python process whose command line contains `run.py`, and then stop that process. It must not terminate an unrelated process.

- [ ] **Step 3: Verify the scripts statically and against the local MVP.**

  Run the local Python tests and manually inspect the PowerShell command paths. Expected result: scripts contain loopback-only origin arguments and no Cloudflare secrets.

### Task 2: Add Cloudflare dashboard setup documentation

**Files:**
- Create: `cloudflare/README.md`
- Create: `cloudflare/route-checklist.md`
- Modify: `README.md`

**Interfaces:**
- Documentation must provide the exact dashboard path, hostname, service URL, Windows connector command handling, verification URLs, stop procedure, and failure diagnosis.

- [ ] **Step 1: Document installation and account setup.**

  Explain installing `cloudflared`, creating a tunnel in Cloudflare Dashboard, selecting Windows, and running the dashboard-provided installation command without copying its token into chat or source control.

- [ ] **Step 2: Document the published application route.**

  Specify `demo.yonlab.ai` as the hostname and `http://127.0.0.1:8080` as the service URL. Explicitly state that `www.yonlab.ai` must not be edited.

- [ ] **Step 3: Document verification and teardown.**

  Include local/public health checks, UI check, separate-browser check, and stopping the demo origin/connector.

### Task 3: Run the existing release verification

**Files:**
- Test: `tests/test_*.py`
- Test: `tests/test_frontend.js`
- Test: `scripts/verify.py`

- [ ] **Step 1: Run JavaScript syntax and frontend tests.**

  Run `node --check web/app.js` and `node tests/test_frontend.js`; expected result is zero errors.

- [ ] **Step 2: Run Python unit tests.**

  Run `python3 -m unittest discover -s tests -p 'test_*.py' -v`; expected result is zero failures.

- [ ] **Step 3: Run the release verifier.**

  Run `python3 scripts/verify.py`; expected result is a passing release gate for the unchanged MVP.

### Task 4: Complete user-authorized Cloudflare connection

**Files:**
- No project secret files created.

- [ ] **Step 1: Start the local MVP.**

  In PowerShell, run `.scripts\start_demo.ps1` from the MVP directory and confirm `http://127.0.0.1:8080/api/health`.

- [ ] **Step 2: Install/connect `cloudflared`.**

  In Cloudflare Dashboard, create the named tunnel and run the Windows installation command shown by Cloudflare. Confirm the connector status is healthy.

- [ ] **Step 3: Add the route and verify it.**

  Add the published application route `demo.yonlab.ai` → `http://127.0.0.1:8080`, then verify `/api/health` and `/` from a separate browser.

- [ ] **Step 4: Record the final public URL only after fresh checks.**

  Report the URL and any remaining limitations only after the public checks return the expected results.
