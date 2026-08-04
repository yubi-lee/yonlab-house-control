import json
import unittest
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event
from unittest.mock import patch

from test_support import request_json, request_raw, start_test_server, stop_test_server


CASE_IDS = (
    "duplicate_booking",
    "door_timeout",
    "gateway_offline",
    "occupancy_mismatch",
    "water_leak",
    "energy_spike",
)
CASE_CORRELATIONS = {
    "duplicate_booking": "CASE-DUPLICATE-BOOKING-001",
    "door_timeout": "CASE-DOOR-TIMEOUT-001",
    "gateway_offline": "CASE-GATEWAY-OFFLINE-001",
    "occupancy_mismatch": "CASE-OCCUPANCY-MISMATCH-001",
    "water_leak": "CASE-WATER-LEAK-001",
    "energy_spike": "CASE-ENERGY-SPIKE-001",
}


def request_bytes(server, method, path, body, content_type="application/json"):
    status, _content_type, payload = request_bytes_with_headers(server, method, path, body, content_type)
    return status, payload


def request_bytes_with_headers(server, method, path, body, content_type="application/json"):
    headers = {} if content_type is None else {"Content-Type": content_type}
    request = urllib.request.Request(
        f"http://127.0.0.1:{server.server_port}{path}",
        data=body,
        method=method,
        headers=headers,
    )
    try:
        response = urllib.request.urlopen(request, timeout=3)
    except urllib.error.HTTPError as error:
        return error.code, error.headers.get("Content-Type", ""), json.loads(error.read().decode("utf-8"))
    with response:
        return response.status, response.headers.get("Content-Type", ""), json.loads(response.read().decode("utf-8"))


class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server, cls.thread = start_test_server()

    @classmethod
    def tearDownClass(cls):
        stop_test_server(cls.server)

    def test_health_and_dashboard_are_available(self):
        status, health = request_json(self.server, "GET", "/api/health")
        self.assertEqual(status, 200)
        self.assertEqual(health["status"], "ok")

        status, dashboard = request_json(self.server, "GET", "/api/dashboard")
        self.assertEqual(status, 200)
        self.assertEqual(dashboard["kpis"]["rooms_total"], 6)
        self.assertIn("integrations", dashboard)

    def test_demo_steps_execute_the_full_operating_flow(self):
        for step in ("reset", "reservation", "door", "checkin", "incident", "analyze", "control", "checkout"):
            payload = {"step": step}
            if step in {"door", "control"}:
                payload.update({"role": "admin", "confirm_token": "CONFIRM"})
            status, body = request_json(self.server, "POST", "/api/demo/step", payload)
            self.assertEqual(status, 200, step)
            self.assertEqual(body["step"], step)
            self.assertTrue(body["success"], step)

        status, dashboard = request_json(self.server, "GET", "/api/dashboard")
        self.assertEqual(status, 200)
        self.assertGreaterEqual(dashboard["kpis"]["audit_events"], 8)

    def test_control_endpoint_rejects_missing_confirmation(self):
        request_json(self.server, "POST", "/api/demo/reset", {})
        status, rooms = request_json(self.server, "GET", "/api/rooms")
        self.assertEqual(status, 200)
        room = next(room for room in rooms if room["status"] == "occupied")
        device = next(device for device in room["devices"] if device["type"] == "hvac")

        status, body = request_json(
            self.server,
            "POST",
            f"/api/rooms/{room['id']}/devices/{device['id']}/control",
            {"action": "cooling_on", "role": "operator"},
        )
        self.assertEqual(status, 400)
        self.assertIn("이중 확인", body["error"])

    def test_malformed_route_identifiers_return_controlled_errors(self):
        for path, message in (
            ("/api/reservations/not-a-number/confirm", "예약 ID는 양의 정수여야 합니다."),
            ("/api/reservations/0/confirm", "예약 ID는 양의 정수여야 합니다."),
            ("/api/reservations/-1/confirm", "예약 ID는 양의 정수여야 합니다."),
            ("/api/rooms/not-a-number/incident", "객실 ID는 양의 정수여야 합니다."),
            ("/api/rooms/0/incident", "객실 ID는 양의 정수여야 합니다."),
            ("/api/rooms/-1/incident", "객실 ID는 양의 정수여야 합니다."),
        ):
            status, body = request_json(self.server, "POST", path, {})
            self.assertEqual(status, 400, path)
            self.assertIn(message, body["error"], path)
            self.assertNotIn("invalid literal", body["error"], path)
            self.assertNotIn("server error", body["error"], path)

    def test_case_operations_and_device_lab_get_contracts(self):
        request_json(self.server, "POST", "/api/demo/reset", {})

        status, cases = request_json(self.server, "GET", "/api/demo/cases")
        self.assertEqual(status, 200)
        self.assertEqual(tuple(case["id"] for case in cases), CASE_IDS)
        self.assertTrue(all(case["state"] == "ready" for case in cases))
        self.assertEqual({case["id"]: case["correlation_id"] for case in cases}, CASE_CORRELATIONS)

        status, jobs = request_json(self.server, "GET", "/api/operations")
        self.assertEqual(status, 200)
        self.assertEqual(jobs, [])

        status, lab = request_json(self.server, "GET", "/api/device-lab")
        self.assertEqual(status, 200)
        self.assertEqual(len(lab["devices"]), 60)
        self.assertEqual(len({device["type"] for device in lab["devices"]}), 10)
        self.assertEqual(len(lab["protocols"]), 7)
        self.assertIn("validation_summary", lab)
        self.assertIn("mqtt", lab)
        self.assertIn("operation_jobs", lab)
        self.assertIn("active_cases", lab)

    def test_case_trigger_and_recover_return_dashboard_and_correlated_job(self):
        request_json(self.server, "POST", "/api/demo/reset", {})

        status, triggered = request_json(self.server, "POST", "/api/demo/cases/duplicate_booking/trigger", {})
        self.assertEqual(status, 200)
        self.assertEqual(set(triggered), {"success", "data", "dashboard"})
        self.assertTrue(triggered["success"])
        self.assertEqual(triggered["data"]["state"], "active")
        self.assertIn("dashboard", triggered)

        status, jobs = request_json(self.server, "GET", "/api/operations")
        self.assertEqual(status, 200)
        self.assertEqual(jobs[0]["correlation_id"], triggered["data"]["correlation_id"])
        self.assertEqual(jobs[0]["state"], "queued")

        status, recovered = request_json(self.server, "POST", "/api/demo/cases/duplicate_booking/recover", {})
        self.assertEqual(status, 200)
        self.assertEqual(set(recovered), {"success", "data", "dashboard"})
        self.assertTrue(recovered["success"])
        self.assertEqual(recovered["data"]["state"], "recovered")
        self.assertIn("dashboard", recovered)

    def test_water_leak_recovery_requires_admin_and_confirmation(self):
        request_json(self.server, "POST", "/api/demo/reset", {})
        status, _ = request_json(self.server, "POST", "/api/demo/cases/water_leak/trigger", {})
        self.assertEqual(status, 200)

        status, body = request_json(self.server, "POST", "/api/demo/cases/water_leak/recover", {"role": "operator"})
        self.assertEqual(status, 403)
        self.assertIn("관리자", body["error"])

        status, body = request_json(self.server, "POST", "/api/demo/cases/water_leak/recover", {"role": "admin"})
        self.assertEqual(status, 400)
        self.assertIn("이중 확인", body["error"])

        status, body = request_json(self.server, "POST", "/api/demo/cases/water_leak/recover", {"role": "admin", "confirm_token": "CONFIRM"})
        self.assertEqual(status, 200)
        self.assertEqual(body["data"]["state"], "recovered")

    def test_demo_control_step_requires_admin_and_exact_confirmation(self):
        for step in ("reset", "reservation", "door", "checkin", "incident", "analyze"):
            payload = {"step": step}
            if step == "door":
                payload["role"] = "admin"
            status, _ = request_json(self.server, "POST", "/api/demo/step", payload)
            self.assertEqual(status, 200, step)

        for role in ("operator", "partner"):
            status, body = request_json(
                self.server,
                "POST",
                "/api/demo/step",
                {"step": "control", "role": role, "confirm_token": "CONFIRM"},
            )
            self.assertEqual(status, 403, role)
            expected_error = (
                "파트너 역할은 조회 전용이며 상태 변경 작업을 실행할 수 없습니다."
                if role == "partner"
                else "발표 시나리오 원격 조치는 관리자 역할만 실행할 수 있습니다."
            )
            self.assertEqual(body, {"error": expected_error})

        for confirm_token in (None, "confirm", "CONFIRM "):
            payload = {"step": "control", "role": "admin"}
            if confirm_token is not None:
                payload["confirm_token"] = confirm_token
            status, body = request_json(self.server, "POST", "/api/demo/step", payload)
            self.assertEqual(status, 400, confirm_token)
            self.assertEqual(body, {"error": "발표 시나리오 원격 조치는 이중 확인이 필요합니다. 확인 토큰을 전달하세요."})

        status, dashboard = request_json(self.server, "GET", "/api/dashboard")
        self.assertEqual(status, 200)
        self.assertEqual(dashboard["scenario"], {"step": "analyze", "progress": 63, "status": "in_progress"})
        status, events = request_json(self.server, "GET", "/api/events?limit=80")
        self.assertEqual(status, 200)
        before_control_events = sum(event["kind"] == "control" for event in events)

        status, body = request_json(
            self.server,
            "POST",
            "/api/demo/step",
            {"step": "control", "role": "admin", "confirm_token": "CONFIRM"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(body["step"], "control")
        self.assertEqual(body["progress"], 75)
        status, events = request_json(self.server, "GET", "/api/events?limit=80")
        self.assertEqual(status, 200)
        self.assertEqual(sum(event["kind"] == "control" for event in events), before_control_events + 1)

    def test_all_case_pairs_and_reset_restore_the_baseline(self):
        request_json(self.server, "POST", "/api/demo/reset", {})
        for case_id in CASE_IDS:
            status, body = request_json(self.server, "POST", f"/api/demo/cases/{case_id}/trigger", {})
            self.assertEqual(status, 200, case_id)
            self.assertEqual(body["data"]["state"], "active", case_id)
            recovery = {"role": "admin", "confirm_token": "CONFIRM"} if case_id == "water_leak" else {}
            status, body = request_json(self.server, "POST", f"/api/demo/cases/{case_id}/recover", recovery)
            self.assertEqual(status, 200, case_id)
            self.assertEqual(body["data"]["state"], "recovered", case_id)

        status, body = request_json(self.server, "POST", "/api/demo/reset", {})
        self.assertEqual(status, 200)
        self.assertTrue(body["success"])
        status, cases = request_json(self.server, "GET", "/api/demo/cases")
        self.assertEqual(status, 200)
        self.assertTrue(all(case["state"] == "ready" for case in cases))
        status, jobs = request_json(self.server, "GET", "/api/operations")
        self.assertEqual(status, 200)
        self.assertEqual(jobs, [])

    def test_case_routes_reject_unknown_ids_actions_and_extra_segments(self):
        for path, expected_status in (
            ("/api/demo/cases/not-a-case/trigger", 400),
            ("/api/demo/cases/door_timeout/launch", 400),
            ("/api/demo/cases/door_timeout/trigger/extra", 404),
        ):
            status, body = request_json(self.server, "POST", path, {})
            self.assertEqual(status, expected_status, path)
            self.assertIn("error", body)
            self.assertNotIn("server error", body["error"])

    def test_missing_domain_resources_return_generic_korean_not_found_errors(self):
        request_json(self.server, "POST", "/api/demo/reset", {})
        requests = (
            ("/api/reservations/999999/confirm", {}),
            ("/api/rooms/999999/incident", {}),
            ("/api/rooms/203/devices/not-a-device/control", {"action": "cooling_on", "role": "admin", "confirm_token": "CONFIRM"}),
        )
        for path, payload in requests:
            status, body = request_json(self.server, "POST", path, payload)
            self.assertEqual(status, 404, path)
            self.assertEqual(body, {"error": "요청한 운영 리소스를 찾을 수 없습니다."}, path)
            for internal_detail in ("reservation", "room", "device", "not found", "'", "sqlite", "traceback", "invalid literal"):
                self.assertNotIn(internal_detail, body["error"].lower(), path)

    def test_case_state_errors_are_korean_controlled_json(self):
        request_json(self.server, "POST", "/api/demo/reset", {})
        requests = (
            ("/api/demo/cases/door_timeout/recover", {}, "활성 상태"),
            ("/api/demo/cases/door_timeout/trigger", {}, None),
            ("/api/demo/cases/door_timeout/trigger", {}, "준비 상태"),
            ("/api/demo/cases/door_timeout/recover", {}, None),
            ("/api/demo/cases/door_timeout/recover", {}, "활성 상태"),
        )
        for path, payload, error_text in requests:
            status, body = request_json(self.server, "POST", path, payload)
            if error_text is None:
                self.assertEqual(status, 200, path)
            else:
                self.assertEqual(status, 400, path)
                self.assertIn(error_text, body["error"], path)
                self.assertNotIn("ready", body["error"].lower(), path)
                self.assertNotIn("active", body["error"].lower(), path)
                self.assertNotIn("'", body["error"], path)

    def test_json_response_content_type_and_vendor_json_request_contract(self):
        request_json(self.server, "POST", "/api/demo/reset", {})
        status, content_type, body = request_bytes_with_headers(
            self.server,
            "POST",
            "/api/demo/cases/energy_spike/trigger",
            b"{}",
            "application/problem+json",
        )
        self.assertEqual(status, 200)
        self.assertEqual(content_type, "application/json; charset=utf-8")
        self.assertEqual(set(body), {"success", "data", "dashboard"})

    def test_post_rejects_non_object_invalid_and_oversized_json(self):
        for body in (b"[]", b'"text"', b"null", b"{", b"\xff"):
            status, response = request_bytes(self.server, "POST", "/api/demo/reset", body)
            self.assertEqual(status, 400, body)
            self.assertIn("error", response)
            self.assertNotIn("server error", response["error"])
            self.assertNotIn("list has no attribute", response["error"])

        status, response = request_bytes(self.server, "POST", "/api/demo/reset", b"{}", "text/plain")
        self.assertEqual(status, 400)
        self.assertIn("error", response)

        status, response = request_bytes(self.server, "POST", "/api/demo/reset", b"x" * (1024 * 1024 + 1))
        self.assertEqual(status, 413)
        self.assertIn("error", response)

    def test_post_field_types_enums_and_event_limits_are_controlled(self):
        cases = (
            ("POST", "/api/demo/reset", {"role": []}),
            ("POST", "/api/demo/reset", {"role": "unknown"}),
            ("POST", "/api/demo/step", {"step": []}),
            ("POST", "/api/demo/step", {"step": "control", "role": []}),
            ("POST", "/api/demo/step", {"step": "control", "role": "unknown"}),
            ("POST", "/api/demo/step", {"step": "control", "role": "admin", "confirm_token": []}),
            ("POST", "/api/ai/query", {"query": {}}),
            ("POST", "/api/rooms/203/incident", {"kind": []}),
            ("POST", "/api/rooms/203/incident", {"kind": "unknown"}),
            ("POST", "/api/rooms/203/devices/203-hvac/control", {"action": [], "role": "operator"}),
            ("POST", "/api/rooms/203/devices/203-hvac/control", {"action": "unknown", "role": "operator"}),
            ("POST", "/api/rooms/203/devices/203-hvac/control", {"action": "cooling_on", "role": "unknown", "confirm_token": "CONFIRM"}),
            ("POST", "/api/demo/cases/water_leak/recover", {"role": [], "confirm_token": "CONFIRM"}),
            ("POST", "/api/demo/cases/water_leak/recover", {"role": "admin", "confirm_token": []}),
        )
        for method, path, payload in cases:
            status, body = request_json(self.server, method, path, payload)
            self.assertEqual(status, 400, path)
            self.assertIn("error", body)
            self.assertNotIn("server error", body["error"])

        for limit in ("zero", "0", "-1"):
            status, body = request_json(self.server, "GET", f"/api/events?limit={limit}")
            self.assertEqual(status, 400, limit)
            self.assertIn("error", body)
            self.assertNotIn("invalid literal", body["error"])

    def test_static_spa_assets_are_served_from_web_root(self):
        for path, content_type in (("/", "text/html"), ("/web/app.js", "text/javascript"), ("/web/styles.css", "text/css")):
            status, actual_type, body = request_raw(self.server, "GET", path)
            self.assertEqual(status, 200, path)
            self.assertIn(content_type, actual_type, path)
            self.assertGreater(len(body), 500, path)

    def test_get_static_traversal_and_unknown_route_errors_are_stable_korean(self):
        requests = (
            ("/web/does-not-exist.js", 404, "정적 파일을 찾을 수 없습니다."),
            ("/web/%2e%2e/app.py", 400, "올바르지 않은 요청 경로입니다."),
            ("/web/%00.js", 400, "올바르지 않은 요청 경로입니다."),
            ("/api/does-not-exist", 404, "요청 경로를 찾을 수 없습니다."),
        )
        for path, expected_status, expected_message in requests:
            status, body = request_json(self.server, "GET", path)
            self.assertEqual(status, expected_status, path)
            self.assertEqual(body, {"error": expected_message}, path)

    def test_partner_role_is_read_only_for_every_mutation_api(self):
        status, _ = request_json(self.server, "POST", "/api/demo/reset", {})
        self.assertEqual(status, 200)
        status, before = request_json(self.server, "GET", "/api/dashboard")
        self.assertEqual(status, 200)
        mutations = [
            ("/api/demo/reset", {"role": "partner"}),
            *[
                ("/api/demo/step", {"step": step, "role": "partner", "confirm_token": "CONFIRM"})
                for step in ("reset", "reservation", "door", "checkin", "incident", "analyze", "control", "checkout")
            ],
            ("/api/reservations/1001/confirm", {"role": "partner"}),
            ("/api/reservations/1001/door-code", {"role": "partner"}),
            ("/api/reservations/1001/check-in", {"role": "partner"}),
            ("/api/reservations/1002/check-out", {"role": "partner"}),
            ("/api/rooms/203/incident", {"kind": "temperature", "role": "partner"}),
            ("/api/demo/cases/energy_spike/trigger", {"role": "partner"}),
            ("/api/demo/cases/energy_spike/recover", {"role": "partner"}),
            (
                "/api/rooms/203/devices/203-hvac/control",
                {"action": "cooling_on", "role": "partner", "confirm_token": "CONFIRM"},
            ),
        ]
        for path, payload in mutations:
            status, body = request_json(self.server, "POST", path, payload)
            self.assertEqual(status, 403, path)
            self.assertEqual(
                body,
                {"error": "파트너 역할은 조회 전용이며 상태 변경 작업을 실행할 수 없습니다."},
                path,
            )

        status, answer = request_json(
            self.server,
            "POST",
            "/api/ai/query",
            {"query": "현재 운영 현황", "role": "partner"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(answer["query"], "현재 운영 현황")
        status, after = request_json(self.server, "GET", "/api/dashboard")
        self.assertEqual(status, 200)
        self.assertEqual(after, before)

    def test_access_code_and_high_risk_access_require_admin_without_default_bypass(self):
        request_json(self.server, "POST", "/api/demo/reset", {})
        status, _ = request_json(self.server, "POST", "/api/reservations/1001/confirm", {})
        self.assertEqual(status, 200)

        for payload in ({}, {"role": "operator"}):
            status, body = request_json(self.server, "POST", "/api/reservations/1001/door-code", payload)
            self.assertEqual(status, 403, payload)
            self.assertIn("관리자", body["error"])
        status, body = request_json(
            self.server,
            "POST",
            "/api/reservations/1001/door-code",
            {"role": "admin"},
        )
        self.assertEqual(status, 200)
        self.assertTrue(body["data"]["door_code"])

        request_json(self.server, "POST", "/api/demo/reset", {})
        self.assertEqual(request_json(self.server, "POST", "/api/demo/step", {"step": "reservation"})[0], 200)
        for payload in ({"step": "door"}, {"step": "door", "role": "operator"}):
            status, body = request_json(self.server, "POST", "/api/demo/step", payload)
            self.assertEqual(status, 403, payload)
            self.assertIn("관리자", body["error"])
        status, body = request_json(
            self.server,
            "POST",
            "/api/demo/step",
            {"step": "door", "role": "admin"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(body["step"], "door")

        control_path = "/api/rooms/203/devices/203-lock/control"
        status, body = request_json(
            self.server,
            "POST",
            control_path,
            {"action": "door_unlock", "role": "operator", "confirm_token": "CONFIRM"},
        )
        self.assertEqual(status, 403)
        self.assertIn("관리자", body["error"])
        status, body = request_json(
            self.server,
            "POST",
            control_path,
            {"action": "door_unlock", "role": "admin", "confirm_token": "CONFIRM"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(body["data"]["action"], "door_unlock")

    def test_operator_keeps_ordinary_mutation_permissions(self):
        request_json(self.server, "POST", "/api/demo/reset", {})
        status, _ = request_json(
            self.server,
            "POST",
            "/api/rooms/203/incident",
            {"kind": "temperature", "role": "operator"},
        )
        self.assertEqual(status, 200)
        status, _ = request_json(
            self.server,
            "POST",
            "/api/rooms/203/devices/203-hvac/control",
            {"action": "cooling_on", "role": "operator", "confirm_token": "CONFIRM"},
        )
        self.assertEqual(status, 200)
        status, _ = request_json(
            self.server,
            "POST",
            "/api/demo/cases/energy_spike/trigger",
            {"role": "operator"},
        )
        self.assertEqual(status, 200)
        status, _ = request_json(
            self.server,
            "POST",
            "/api/demo/cases/energy_spike/recover",
            {"role": "operator"},
        )
        self.assertEqual(status, 200)

    def test_reset_response_excludes_case_started_while_snapshot_is_composed(self):
        mutate_and_snapshot = getattr(self.server.store, "mutate_and_snapshot", None)
        self.assertIsNotNone(
            mutate_and_snapshot,
            "API reset must use the store's lock-scoped mutation snapshot operation",
        )
        request_json(self.server, "POST", "/api/demo/reset", {})
        original_reset = self.server.store.reset_demo
        reset_paused = Barrier(2)
        case_started = Event()
        case_finished = Event()

        def paused_reset():
            result = original_reset()
            reset_paused.wait(timeout=2)
            if not case_started.wait(timeout=2):
                raise AssertionError("case request did not reach the test barrier")
            case_finished.wait(timeout=0.5)
            return result

        def trigger_case():
            case_started.set()
            response = request_json(
                self.server,
                "POST",
                "/api/demo/cases/energy_spike/trigger",
                {"role": "operator"},
            )
            case_finished.set()
            return response

        with patch.object(self.server.store, "reset_demo", side_effect=paused_reset):
            with ThreadPoolExecutor(max_workers=2) as executor:
                reset_future = executor.submit(
                    request_json,
                    self.server,
                    "POST",
                    "/api/demo/reset",
                    {"role": "operator"},
                )
                reset_paused.wait(timeout=2)
                case_future = executor.submit(trigger_case)
                reset_status, reset_body = reset_future.result(timeout=3)
                case_status, case_body = case_future.result(timeout=3)

        self.assertEqual(reset_status, 200)
        self.assertEqual(reset_body["dashboard"]["active_cases"], [])
        self.assertEqual(reset_body["dashboard"]["operation_jobs"], [])
        self.assertEqual(reset_body["dashboard"]["kpis"]["cases_active"], 0)
        self.assertEqual(case_status, 200)
        self.assertEqual(case_body["data"]["state"], "active")
        request_json(self.server, "POST", "/api/demo/reset", {})


if __name__ == "__main__":
    unittest.main()
