import json
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
VERSION = "v0.2"
SCREEN_LABELS = (
    "통합 개요",
    "객실 관제",
    "예약·동기화",
    "장치·MQTT",
    "이벤트·감사",
    "에너지·프라이싱",
    "AI 운영지원",
    "연동센터",
    "시나리오 랩",
)
PROOF_LABELS = ("MVP 구현", "SIMULATED ADAPTER", "DESIGN READY")
CASE_IDS = (
    "duplicate_booking",
    "door_timeout",
    "gateway_offline",
    "occupancy_mismatch",
    "water_leak",
    "energy_spike",
)
DEVICE_TYPES = {
    "door_lock",
    "edge_camera",
    "gateway",
    "hvac",
    "leak_sensor",
    "light",
    "occupancy_sensor",
    "sensor",
    "smart_meter",
    "smart_valve",
}
PROTOCOLS = {"BLE", "MQTT", "Matter", "Modbus", "RTSP/ONVIF", "Tuya", "Zigbee"}
PARTNER_READ_ONLY_MESSAGE = "파트너 역할은 조회 전용이며 상태 변경 작업을 실행할 수 없습니다."


def request(port, method, path, payload=None):
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data, method=method, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=5) as response:
        raw = response.read()
        content_type = response.headers.get("Content-Type", "")
        if "json" in content_type:
            return response.status, json.loads(raw.decode("utf-8"))
        return response.status, raw


def request_error(port, method, path, payload=None):
    try:
        request(port, method, path, payload)
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8")
        return exc.code, json.loads(raw)
    raise AssertionError(f"expected HTTP error: {method} {path}")


def verify_static_release_shell():
    index = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    app = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
    if "YOnLab House Control" not in index or VERSION not in index:
        raise AssertionError("SPA release identity must be YOnLab House Control v0.2")
    if index.count('class="nav-item') != len(SCREEN_LABELS):
        raise AssertionError("SPA navigation must contain exactly nine screen entries")
    for label in SCREEN_LABELS:
        if label not in index or label not in app:
            raise AssertionError(f"required screen label missing: {label}")
    for label in PROOF_LABELS:
        if label not in app:
            raise AssertionError(f"required implementation-level label missing: {label}")
    for case_id in CASE_IDS:
        if case_id not in app:
            raise AssertionError(f"required unusual-case marker missing: {case_id}")
    if "[object Promise]" in app:
        raise AssertionError("raw Promise text found in frontend source")
    print("Static release shell: YOnLab House Control v0.2 · 9 screens · 3 proof levels · 6 cases PASS")


def main():
    verify_static_release_shell()
    help_result = subprocess.run([sys.executable, "run.py", "--help"], cwd=ROOT, check=True, capture_output=True, text=True)
    assert "YOnLab House Control MVP v0.2" in help_result.stdout
    subprocess.run(["node", "--check", "web/app.js"], cwd=ROOT, check=True)
    subprocess.run(["node", "tests/test_frontend.js"], cwd=ROOT, check=True)
    subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"], cwd=ROOT, check=True)
    compile_targets = [ROOT / "app.py", ROOT / "domain.py", ROOT / "mqtt_simulator.py", ROOT / "run.py"]
    for target in compile_targets:
        compile(target.read_text(encoding="utf-8"), str(target), "exec")
    for asset in (ROOT / "web" / "index.html", ROOT / "web" / "styles.css", ROOT / "web" / "app.js"):
        if not asset.exists() or asset.stat().st_size < 500:
            raise SystemExit(f"static asset missing or too small: {asset}")

    with tempfile.TemporaryDirectory(prefix="house-control-verify-") as directory:
        port = 18765
        process = subprocess.Popen([sys.executable, "-u", "run.py", "--port", str(port), "--db", str(Path(directory) / "verify.sqlite3")], cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            for _ in range(30):
                try:
                    status, health = request(port, "GET", "/api/health")
                    if status == 200 and health["status"] == "ok":
                        break
                except (urllib.error.URLError, ConnectionError):
                    time.sleep(0.1)
            else:
                raise SystemExit("server did not become healthy")
            assert health["service"] == "house-control"
            assert health["version"] == VERSION
            identity_request = urllib.request.Request(f"http://127.0.0.1:{port}/api/health")
            with urllib.request.urlopen(identity_request, timeout=5) as identity_response:
                assert identity_response.headers["Server"].startswith("YOnLab-House-Control/0.2")
            startup_banner = process.stdout.readline().strip()
            assert startup_banner.startswith("YOnLab House Control MVP v0.2 running at ")
            for asset_path in ("/", "/web/app.js", "/web/styles.css"):
                asset_status, _ = request(port, "GET", asset_path)
                if asset_status != 200:
                    raise SystemExit(f"static asset failed: {asset_path} -> {asset_status}")

            status, partner_baseline = request(port, "GET", "/api/dashboard")
            assert status == 200
            partner_mutation_probes = (
                ("/api/demo/reset", {"role": "partner"}),
                ("/api/demo/step", {"step": "reservation", "role": "partner"}),
                ("/api/reservations/1001/confirm", {"role": "partner"}),
                ("/api/reservations/1001/door-code", {"role": "partner"}),
                ("/api/rooms/203/incident", {"kind": "temperature", "role": "partner"}),
                ("/api/demo/cases/energy_spike/trigger", {"role": "partner"}),
                ("/api/demo/cases/energy_spike/recover", {"role": "partner"}),
                (
                    "/api/rooms/203/devices/203-hvac/control",
                    {"action": "cooling_on", "role": "partner", "confirm_token": "CONFIRM"},
                ),
            )
            for path, payload in partner_mutation_probes:
                denied_status, denied = request_error(port, "POST", path, payload)
                assert denied_status == 403 and denied == {"error": PARTNER_READ_ONLY_MESSAGE}
            status, partner_answer = request(port, "POST", "/api/ai/query", {"query": "현재 운영 현황", "role": "partner"})
            assert status == 200 and partner_answer["query"] == "현재 운영 현황"
            status, partner_after = request(port, "GET", "/api/dashboard")
            assert status == 200 and partner_after == partner_baseline

            for denied_role, denied_message in (
                ("operator", "관리자 역할"),
                ("partner", PARTNER_READ_ONLY_MESSAGE),
            ):
                denied_status, denied = request_error(
                    port,
                    "POST",
                    "/api/reservations/1003/door-code",
                    {"role": denied_role},
                )
                assert denied_status == 403 and denied_message in denied["error"]
            status, direct_door = request(port, "POST", "/api/reservations/1003/door-code", {"role": "admin"})
            assert status == 200 and direct_door["success"] and direct_door["data"]["door_code"]

            for step in ("reset", "reservation", "door", "checkin", "incident", "analyze", "control", "checkout"):
                step_payload = {"step": step}
                if step in {"door", "control"}:
                    denied_status, denied = request_error(
                        port,
                        "POST",
                        "/api/demo/step",
                        {"step": step, "role": "operator", "confirm_token": "CONFIRM"},
                    )
                    assert denied_status == 403 and "관리자 역할" in denied["error"]
                    denied_status, denied = request_error(
                        port,
                        "POST",
                        "/api/demo/step",
                        {"step": step, "role": "partner", "confirm_token": "CONFIRM"},
                    )
                    assert denied_status == 403 and denied == {"error": PARTNER_READ_ONLY_MESSAGE}
                    step_payload.update({"role": "admin"})
                if step == "control":
                    unconfirmed_status, unconfirmed = request_error(port, "POST", "/api/demo/step", {"step": step, "role": "admin"})
                    assert unconfirmed_status == 400 and "이중 확인" in unconfirmed["error"]
                    state_status, state_dashboard = request(port, "GET", "/api/dashboard")
                    assert state_status == 200 and state_dashboard["scenario"] == {"step": "analyze", "progress": 63, "status": "in_progress"}
                    step_payload.update({"confirm_token": "CONFIRM"})
                status, result = request(port, "POST", "/api/demo/step", step_payload)
                if status != 200 or not result.get("success"):
                    raise SystemExit(f"scenario step failed: {step} -> {status} {result}")
                assert result["dashboard"]["scenario"]["step"] == step
                assert result["dashboard"]["scenario"]["progress"] == result["progress"]
                if step == "incident":
                    incident_correlation = "INCIDENT-203-TEMPERATURE-001"
                    assert result["data"]["correlation_id"] == incident_correlation
                    mqtt_status, mqtt_messages = request(port, "GET", "/api/mqtt")
                    assert mqtt_status == 200 and any(message["correlation_id"] == incident_correlation for message in mqtt_messages)
                    events_status, events = request(port, "GET", "/api/events?limit=80")
                    assert events_status == 200 and any(
                        event["kind"] == "incident" and event["metadata"].get("correlation_id") == incident_correlation
                        for event in events
                    )
            status, dashboard = request(port, "GET", "/api/dashboard")
            assert status == 200 and dashboard["scenario"]["progress"] == 100
            status, cases = request(port, "GET", "/api/demo/cases")
            assert status == 200 and tuple(case["id"] for case in cases) == CASE_IDS
            assert "energy" in next(case for case in cases if case["id"] == "water_leak")["affected_screens"]
            status, operations = request(port, "GET", "/api/operations")
            assert status == 200 and operations == []
            status, lab = request(port, "GET", "/api/device-lab")
            assert status == 200 and {"devices", "protocols", "validation_summary", "mqtt", "operation_jobs", "active_cases"} <= set(lab)
            assert len(lab["devices"]) == 60
            assert {device["type"] for device in lab["devices"]} == DEVICE_TYPES
            assert set(lab["protocols"]) == PROTOCOLS
            assert lab["validation_summary"] == {"passed": 60, "attention": 0, "mode": "DEMONSTRATOR PROFILES"}
            malformed_status, malformed = request_error(port, "POST", "/api/reservations/%5Bobject%20Object%5D/confirm", {})
            assert malformed_status == 400
            malformed_text = json.dumps(malformed, ensure_ascii=False)
            assert "[object Promise]" not in malformed_text
            assert "invalid literal" not in malformed_text
            for case_id in CASE_IDS:
                status, triggered = request(port, "POST", f"/api/demo/cases/{case_id}/trigger", {"role": "operator"})
                assert status == 200 and triggered["success"] and triggered["data"]["state"] == "active"
                correlation_id = triggered["data"]["correlation_id"]
                assert any(case["id"] == case_id and case["state"] == "active" for case in triggered["dashboard"]["active_cases"])
                assert any(job["correlation_id"] == correlation_id for job in triggered["dashboard"]["operation_jobs"])
                status, operations = request(port, "GET", "/api/operations")
                assert status == 200 and operations and operations[0]["correlation_id"] == correlation_id
                if case_id == "gateway_offline":
                    status, active_lab = request(port, "GET", "/api/device-lab")
                    gateway = next(device for device in active_lab["devices"] if device["id"] == "203-gateway")
                    assert status == 200 and gateway["status"] == "offline"
                    assert gateway["state"]["twin"]["desired"]["queue_depth"] == 0
                    assert gateway["state"]["twin"]["reported"]["queue_depth"] == 1
                if case_id == "water_leak":
                    status, active_lab = request(port, "GET", "/api/device-lab")
                    leak = next(device for device in active_lab["devices"] if device["id"] == "201-leak")
                    assert status == 200 and leak["state"]["twin"]["reported"]["leak"] is True
                    status, active_energy = request(port, "GET", "/api/energy")
                    assert status == 200 and active_energy["water_status"] == "leak_detected"
                if case_id == "water_leak":
                    denied_status, denied = request_error(port, "POST", f"/api/demo/cases/{case_id}/recover", {"role": "operator"})
                    assert denied_status == 403 and "관리자" in denied["error"]
                    unconfirmed_status, unconfirmed = request_error(port, "POST", f"/api/demo/cases/{case_id}/recover", {"role": "admin"})
                    assert unconfirmed_status == 400 and "이중 확인" in unconfirmed["error"]
                recovery = {"role": "admin", "confirm_token": "CONFIRM"} if case_id == "water_leak" else {"role": "operator"}
                status, recovered = request(port, "POST", f"/api/demo/cases/{case_id}/recover", recovery)
                assert status == 200 and recovered["success"] and recovered["data"]["state"] == "recovered"
                assert not any(case["id"] == case_id for case in recovered["dashboard"]["active_cases"])
                recovered_jobs = [job for job in recovered["dashboard"]["operation_jobs"] if job["correlation_id"] == correlation_id]
                assert recovered_jobs and recovered_jobs[0]["state"] in {"completed", "replayed"}
                if case_id == "gateway_offline":
                    status, recovered_lab = request(port, "GET", "/api/device-lab")
                    gateway = next(device for device in recovered_lab["devices"] if device["id"] == "203-gateway")
                    replay = next(message for message in recovered_lab["mqtt"] if message["correlation_id"] == correlation_id and message["ack_state"] == "replayed")
                    assert status == 200 and gateway["status"] == "online"
                    assert gateway["state"]["twin"]["reported"]["queue_depth"] == 0
                    assert replay["replayed"] is True
                if case_id == "water_leak":
                    status, recovered_lab = request(port, "GET", "/api/device-lab")
                    leak = next(device for device in recovered_lab["devices"] if device["id"] == "201-leak")
                    valve = next(device for device in recovered_lab["devices"] if device["id"] == "201-valve")
                    assert status == 200 and leak["state"]["twin"]["reported"]["leak"] is False
                    assert valve["state"]["twin"]["desired"]["valve"] == "closed"
                    assert valve["state"]["twin"]["reported"]["valve"] == "closed"
                    status, recovered_energy = request(port, "GET", "/api/energy")
                    assert status == 200 and recovered_energy["water_status"] == "cutoff"
            status, reset = request(port, "POST", "/api/demo/reset", {"role": "operator"})
            assert status == 200 and reset["success"]
            status, cases = request(port, "GET", "/api/demo/cases")
            assert status == 200 and all(case["state"] == "ready" for case in cases)
            status, operations = request(port, "GET", "/api/operations")
            assert status == 200 and operations == []
            status, dashboard = request(port, "GET", "/api/dashboard")
            assert status == 200 and dashboard["kpis"]["cases_active"] == 0 and dashboard["kpis"]["jobs_open"] == 0
            print("HTTP smoke: v0.2 identity · admin door/control · partner read-only · atomic snapshots · incident correlation · MQTT replay · 60/10/7 · 6 cases · reset PASS")
        finally:
            process.terminate()
            process.wait(timeout=5)
    print("Verification PASS")


if __name__ == "__main__":
    main()
