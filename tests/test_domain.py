import copy
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier, Event
from unittest.mock import patch

from domain import HospitalityStore
from mqtt_simulator import MQTTSimulator


class InjectedFailure(BaseException):
    pass


class HospitalityStoreTests(unittest.TestCase):
    def setUp(self):
        self.store = HospitalityStore(":memory:")

    def tearDown(self):
        self.store.close()

    def store_state(self):
        tables = (
            "rooms",
            "devices",
            "reservations",
            "events",
            "energy_points",
            "integrations",
            "operation_jobs",
        )
        return {
            "sql": {
                table: [tuple(row) for row in self.store.conn.execute(f"SELECT * FROM {table} ORDER BY rowid")]
                for table in tables
            },
            "case_states": copy.deepcopy(self.store._case_states),
            "scenario": copy.deepcopy(self.store._scenario),
            "mqtt_messages": copy.deepcopy(self.store.mqtt.messages),
            "mqtt_sequence": self.store.mqtt.sequence,
            "in_transaction": self.store.conn.in_transaction,
        }

    def test_demo_reset_seeds_presenter_ready_operating_data(self):
        summary = self.store.reset_demo()

        self.assertEqual(summary["rooms"], 6)
        self.assertGreaterEqual(summary["devices"], 36)
        self.assertGreaterEqual(summary["reservations"], 3)
        self.assertTrue(any(room["status"] == "occupied" for room in self.store.rooms()))

    def test_device_seed_exposes_diverse_demonstrator_twins(self):
        devices = self.store.devices()

        self.assertEqual(len(devices), 60)
        self.assertEqual(len({device["type"] for device in devices}), 10)
        self.assertEqual(len({device["protocol"] for device in devices}), 7)
        for device in devices:
            with self.subTest(device=device["id"]):
                state = device["state"]
                self.assertIsInstance(state, dict)
                self.assertEqual(state["profile"]["provenance"], "DEMONSTRATOR")
                self.assertTrue(state["firmware"])
                self.assertTrue(state["last_seen"])
                self.assertIn("desired", state["twin"])
                self.assertIn("reported", state["twin"])
                self.assertIn(state["validation"]["status"], {"passed", "attention"})

    def test_reset_clears_jobs_mqtt_and_case_mutations(self):
        self.store.trigger_case("gateway_offline")
        self.assertTrue(self.store.operation_jobs())
        self.assertTrue(self.store.mqtt.recent())

        self.store.reset_demo()

        self.assertEqual(self.store.operation_jobs(), [])
        self.assertEqual(self.store.mqtt.recent(), [])
        self.assertTrue(all(case["state"] == "ready" for case in self.store.case_catalog()))

    def test_failed_reset_keeps_prior_snapshot_visible_to_second_connection(self):
        with tempfile.TemporaryDirectory() as directory:
            db_path = str(Path(directory) / "atomic-reset.db")
            store = HospitalityStore(db_path)
            observer = sqlite3.connect(db_path)
            self.addCleanup(observer.close)
            self.addCleanup(store.close)
            before = observer.execute("SELECT id, status FROM rooms ORDER BY id").fetchall()

            with patch.object(store, "_twin_state", side_effect=RuntimeError("injected seed failure")):
                with self.assertRaisesRegex(RuntimeError, "injected seed failure"):
                    store.reset_demo()

            after = observer.execute("SELECT id, status FROM rooms ORDER BY id").fetchall()
            self.assertEqual(len(before), 6)
            self.assertEqual(after, before)
            self.assertEqual(len(store.rooms()), 6)

    def test_failed_reset_restores_sql_runtime_and_mqtt_on_base_exception(self):
        self.store.run_demo_step("reservation")
        self.store.trigger_case("gateway_offline")
        before = self.store_state()
        original_clear = self.store.mqtt.clear

        def clear_then_fail():
            original_clear()
            self.store._case_states = {case["id"]: "ready" for case in self.store.CASES}
            self.store._scenario = {"step": "reset", "progress": 0, "status": "ready"}
            raise InjectedFailure("injected reset failure")

        with patch.object(self.store.mqtt, "clear", side_effect=clear_then_fail):
            with self.assertRaisesRegex(InjectedFailure, "injected reset failure"):
                self.store.reset_demo()

        self.assertEqual(self.store_state(), before)

    def test_case_trigger_rolls_back_sql_runtime_mqtt_and_transaction_state(self):
        injections = (
            ("duplicate_booking", "_create_job"),
            ("occupancy_mismatch", "_record_event"),
            ("gateway_offline", "mqtt_publish"),
        )
        for case_id, injection in injections:
            with self.subTest(case_id=case_id, injection=injection):
                self.store.reset_demo()
                before = self.store_state()
                if injection == "mqtt_publish":
                    original_publish = self.store.mqtt.publish

                    def publish_then_fail(*args, **kwargs):
                        original_publish(*args, **kwargs)
                        raise InjectedFailure("injected MQTT failure")

                    target = patch.object(self.store.mqtt, "publish", side_effect=publish_then_fail)
                else:
                    target = patch.object(
                        self.store,
                        injection,
                        side_effect=InjectedFailure(f"injected {injection} failure"),
                    )
                with target:
                    with self.assertRaises(InjectedFailure):
                        self.store.trigger_case(case_id)

                self.assertEqual(self.store_state(), before)

    def test_case_recovery_rolls_back_sql_runtime_mqtt_and_transaction_state(self):
        injections = (
            ("duplicate_booking", "_record_event"),
            ("gateway_offline", "mqtt_publish"),
        )
        for case_id, injection in injections:
            with self.subTest(case_id=case_id, injection=injection):
                self.store.reset_demo()
                self.store.trigger_case(case_id)
                before = self.store_state()
                if injection == "mqtt_publish":
                    original_publish = self.store.mqtt.publish

                    def publish_then_fail(*args, **kwargs):
                        original_publish(*args, **kwargs)
                        raise InjectedFailure("injected MQTT failure")

                    target = patch.object(self.store.mqtt, "publish", side_effect=publish_then_fail)
                else:
                    target = patch.object(
                        self.store,
                        injection,
                        side_effect=InjectedFailure(f"injected {injection} failure"),
                    )
                with target:
                    with self.assertRaises(InjectedFailure):
                        self.store.recover_case(case_id)

                self.assertEqual(self.store_state(), before)

    def test_mqtt_envelope_carries_correlation_and_delivery_metadata(self):
        mqtt = MQTTSimulator()

        message = mqtt.publish(
            "hotel/test",
            {"value": 1},
            correlation_id="CASE-TEST-001",
            ack_state="replayed",
            retained=True,
            retry_count=2,
        )

        self.assertEqual(message["correlation_id"], "CASE-TEST-001")
        self.assertEqual(message["ack_state"], "replayed")
        self.assertTrue(message["retained"])
        self.assertEqual(message["retry_count"], 2)
        self.assertIn("replayed", message)
        self.assertFalse(message["replayed"])

        replay = mqtt.publish("hotel/test/replay", {"value": 2}, replayed=True)
        self.assertTrue(replay["replayed"])

    def test_mqtt_trace_deep_copies_payload_at_publish_and_read_boundaries(self):
        mqtt = MQTTSimulator()
        payload = {"nested": {"values": [1, 2]}}

        published = mqtt.publish("hotel/test", payload)
        payload["nested"]["values"].append(3)
        published["payload"]["nested"]["values"].append(4)
        first_read = mqtt.recent()
        first_read[0]["payload"]["nested"]["values"].append(5)

        self.assertEqual(mqtt.recent()[0]["payload"], {"nested": {"values": [1, 2]}})

        snapshot_method = getattr(mqtt, "snapshot", None)
        self.assertIsNotNone(snapshot_method, "MQTT snapshot must expose an isolated rollback value")
        snapshot = snapshot_method()
        snapshot["messages"][0]["payload"]["nested"]["values"].append(6)
        snapshot["sequence"] = 999
        self.assertEqual(mqtt.recent()[0]["payload"], {"nested": {"values": [1, 2]}})
        self.assertEqual(mqtt.sequence, 1)

    def test_reservation_to_checkin_and_checkout_updates_room_and_access(self):
        self.store.reset_demo()

        reservation = self.store.reservations()[0]
        self.store.confirm_reservation(reservation["id"])
        issued = self.store.issue_door_code(reservation["id"])
        self.assertEqual(len(issued["door_code"]), 6)

        checked_in = self.store.check_in(reservation["id"])
        self.assertEqual(checked_in["status"], "checked_in")
        room = next(room for room in self.store.rooms() if room["id"] == reservation["room_id"])
        self.assertEqual(room["occupancy"], "occupied")

        checked_out = self.store.check_out(reservation["id"])
        self.assertEqual(checked_out["status"], "checked_out")
        self.assertIsNone(checked_out["door_code"])

    def test_remote_control_requires_role_and_confirmation(self):
        self.store.reset_demo()
        room = next(room for room in self.store.rooms() if room["status"] == "occupied")
        device = next(device for device in self.store.devices(room["id"]) if device["type"] == "hvac")

        with self.assertRaises(PermissionError):
            self.store.control_device(room["id"], device["id"], "cooling_on", role="partner")
        with self.assertRaises(ValueError):
            self.store.control_device(room["id"], device["id"], "cooling_on", role="operator")

        result = self.store.control_device(
            room["id"], device["id"], "cooling_on", role="operator", confirm_token="CONFIRM"
        )
        self.assertEqual(result["result"], "accepted")
        self.assertEqual(result["action"], "cooling_on")

    def test_device_actions_are_type_safe_and_comfort_control_preserves_vacancy(self):
        vacant_room = next(room for room in self.store.rooms() if room["id"] == 102)
        light = next(device for device in vacant_room["devices"] if device["type"] == "light")
        hvac = next(device for device in vacant_room["devices"] if device["type"] == "hvac")

        with self.assertRaises(ValueError):
            self.store.control_device(102, light["id"], "cooling_on", role="admin", confirm_token="CONFIRM")

        self.store.simulate_incident(102, "temperature")
        self.store.control_device(102, hvac["id"], "cooling_on", role="admin", confirm_token="CONFIRM")
        recovered_room = self.store.rooms_by_id()[102]
        self.assertEqual(recovered_room["occupancy"], "vacant")
        self.assertNotEqual(recovered_room["status"], "occupied")

    def test_comfort_control_preserves_unrelated_cleaning_status_and_issue(self):
        before = self.store.rooms_by_id()[201]
        hvac = next(device for device in before["devices"] if device["type"] == "hvac")

        self.store.control_device(201, hvac["id"], "cooling_on", role="admin", confirm_token="CONFIRM")

        after = self.store.rooms_by_id()[201]
        self.assertEqual(after["status"], "cleaning")
        self.assertEqual(after["open_issues"], 1)
        self.assertEqual(after["occupancy"], "vacant")

    def test_repeated_checkin_is_idempotent_without_duplicate_audit_event(self):
        reservation_id = 1001
        self.store.confirm_reservation(reservation_id)
        self.store.issue_door_code(reservation_id)
        self.store.check_in(reservation_id)
        first_count = sum(event["kind"] == "checkin" for event in self.store.events())

        repeated = self.store.check_in(reservation_id)

        self.assertEqual(repeated["status"], "checked_in")
        self.assertEqual(sum(event["kind"] == "checkin" for event in self.store.events()), first_count)

    def test_incident_is_published_and_ai_returns_traceable_local_evidence(self):
        self.store.reset_demo()
        room = next(room for room in self.store.rooms() if room["status"] == "occupied")
        incident = self.store.simulate_incident(room["id"], "temperature")

        self.assertEqual(incident["transport"], "MQTT SIMULATOR")
        self.assertEqual(incident["topic"], f"hotel/room/{room['id']}/telemetry")
        self.assertEqual(incident["correlation_id"], f"INCIDENT-{room['id']}-TEMPERATURE-001")
        self.assertTrue(incident["correlation_id"])
        incident_event = next(event for event in self.store.events() if event["kind"] == "incident")
        self.assertEqual(incident_event["metadata"]["correlation_id"], incident["correlation_id"])
        self.assertEqual(self.store.rooms_by_id()[room["id"]]["status"], "attention")

        answer = self.store.ai_assistant("객실 온도 이상 원인과 조치")
        self.assertEqual(answer["mode"], "ON-PREMISE RAG / SIMULATED")
        self.assertGreaterEqual(len(answer["sources"]), 2)
        self.assertTrue(answer["recommended_actions"])

    def test_case_catalog_rejects_unknown_and_invalid_transitions(self):
        with self.assertRaises(KeyError):
            self.store.trigger_case("not_a_case")

        self.store.trigger_case("water_leak")
        with self.assertRaises(ValueError):
            self.store.trigger_case("water_leak")
        self.store.recover_case("water_leak", role="admin", confirm_token="CONFIRM")
        with self.assertRaises(ValueError):
            self.store.recover_case("water_leak", role="admin", confirm_token="CONFIRM")

    def test_door_timeout_holds_credentials_and_records_fallback_until_recovery(self):
        self.store.confirm_reservation(1001)
        triggered = self.store.trigger_case("door_timeout")

        with self.assertRaisesRegex(ValueError, "보류"):
            self.store.issue_door_code(1001)
        job = self.store.operation_jobs()[0]
        event = next(event for event in self.store.events() if event["metadata"].get("case_id") == "door_timeout")
        self.assertIn("fallback", job["summary"])
        self.assertEqual(event["metadata"]["access_state"], "held")
        self.assertEqual(event["metadata"]["fallback"], "front_desk_manual_key")
        self.assertEqual(job["correlation_id"], triggered["correlation_id"])

        self.store.recover_case("door_timeout")
        self.assertEqual(len(self.store.issue_door_code(1001)["door_code"]), 6)

    def test_water_recovery_requires_admin_confirmation_and_updates_usage_cutoff(self):
        baseline = self.store.energy()
        triggered = self.store.trigger_case("water_leak")
        active = self.store.energy()

        self.assertGreater(active["totals"]["water"], baseline["totals"]["water"])
        self.assertTrue(any(item["marker"] == "water_leak" for item in active["anomalies"]))
        with self.assertRaises(PermissionError):
            self.store.recover_case("water_leak", role="operator", confirm_token="CONFIRM")
        with self.assertRaises(ValueError):
            self.store.recover_case("water_leak", role="admin")
        self.assertEqual(next(case for case in self.store.case_catalog() if case["id"] == "water_leak")["state"], "active")

        recovered = self.store.recover_case("water_leak", role="admin", confirm_token="CONFIRM")
        safe = self.store.energy()
        self.assertEqual(recovered["state"], "recovered")
        self.assertEqual(safe["totals"]["water"], baseline["totals"]["water"])
        self.assertEqual(safe["water_status"], "cutoff")
        recovered_room = self.store.rooms_by_id()[201]
        self.assertEqual(recovered_room["status"], "cleaning")
        self.assertEqual(recovered_room["open_issues"], 1)
        valve_message = next(message for message in self.store.mqtt.recent() if message["payload"].get("action") == "valve_close")
        self.assertEqual(valve_message["correlation_id"], triggered["correlation_id"])

    def test_water_leak_case_names_energy_as_an_affected_evidence_screen(self):
        water_leak = next(case for case in self.store.case_catalog() if case["id"] == "water_leak")

        self.assertIn("energy", water_leak["affected_screens"])

    def test_energy_spike_changes_pricing_cost_signal_until_recovery(self):
        baseline_signal = next(item for item in self.store.pricing()["signals"] if item["label"] == "에너지 비용")

        self.store.trigger_case("energy_spike")
        active_signal = next(item for item in self.store.pricing()["signals"] if item["label"] == "에너지 비용")
        self.store.recover_case("energy_spike")
        recovered_signal = next(item for item in self.store.pricing()["signals"] if item["label"] == "에너지 비용")

        self.assertEqual(baseline_signal, {"label": "에너지 비용", "value": "기준 범위", "impact": "0%"})
        self.assertEqual(active_signal, {"label": "에너지 비용", "value": "비정상 부하 감지", "impact": "자동반영 차단"})
        self.assertEqual(recovered_signal, baseline_signal)

    def test_six_cases_have_deterministic_trigger_and_recovery_evidence(self):
        expected_correlations = {
            "duplicate_booking": "CASE-DUPLICATE-BOOKING-001",
            "door_timeout": "CASE-DOOR-TIMEOUT-001",
            "gateway_offline": "CASE-GATEWAY-OFFLINE-001",
            "occupancy_mismatch": "CASE-OCCUPANCY-MISMATCH-001",
            "water_leak": "CASE-WATER-LEAK-001",
            "energy_spike": "CASE-ENERGY-SPIKE-001",
        }
        mqtt_cases = {"door_timeout", "gateway_offline", "water_leak", "energy_spike"}
        self.assertEqual({case["id"] for case in self.store.case_catalog()}, set(expected_correlations))

        for case_id, expected_correlation in sorted(expected_correlations.items()):
            with self.subTest(case_id=case_id):
                self.store.reset_demo()
                before_events = len(self.store.events())
                triggered = self.store.trigger_case(case_id)
                jobs = self.store.operation_jobs()
                correlated_events = [
                    event for event in self.store.events()
                    if event["metadata"].get("correlation_id") == triggered["correlation_id"]
                ]
                self.assertEqual(triggered["state"], "active")
                self.assertEqual(triggered["correlation_id"], expected_correlation)
                self.assertTrue(jobs)
                self.assertTrue(all(job["correlation_id"] == expected_correlation for job in jobs))
                if case_id in mqtt_cases:
                    self.assertTrue(self.store.mqtt.recent())
                    self.assertTrue(all(message["correlation_id"] == expected_correlation for message in self.store.mqtt.recent()))
                self.assertGreater(len(self.store.events()), before_events)
                self.assertTrue(correlated_events)

                recovery_options = {"role": "admin", "confirm_token": "CONFIRM"} if case_id == "water_leak" else {}
                recovered = self.store.recover_case(case_id, **recovery_options)
                self.assertEqual(recovered["state"], "recovered")
                self.assertIn(self.store.operation_jobs()[0]["state"], {"completed", "replayed"})
                self.assertEqual(self.store.operation_jobs()[0]["correlation_id"], expected_correlation)
                if case_id in mqtt_cases:
                    self.assertTrue(all(message["correlation_id"] == expected_correlation for message in self.store.mqtt.recent()))
                self.assertGreaterEqual(len([
                    event for event in self.store.events()
                    if event["metadata"].get("correlation_id") == triggered["correlation_id"]
                ]), 2)

    def test_case_specific_cross_subsystem_effects_and_safe_recovery(self):
        self.store.trigger_case("duplicate_booking")
        conflict = next(item for item in self.store.reservations() if item["status"] == "conflict")
        self.assertEqual(next(item for item in self.store.integrations() if item["id"] == "cms")["status"], "attention")
        self.store.recover_case("duplicate_booking")
        self.assertEqual(next(item for item in self.store.reservations() if item["id"] == conflict["id"])["status"], "cancelled")

        self.store.reset_demo()
        self.store.trigger_case("door_timeout")
        door = next(item for item in self.store.integrations() if item["id"] == "legacy-door")
        self.assertEqual(door["status"], "attention")
        self.assertGreaterEqual(door["retry_count"], 2)
        self.store.recover_case("door_timeout")
        self.assertEqual(next(item for item in self.store.integrations() if item["id"] == "legacy-door")["status"], "healthy")

        self.store.reset_demo()
        self.store.trigger_case("gateway_offline")
        self.assertEqual(next(item for item in self.store.devices() if item["id"] == "203-gateway")["status"], "offline")
        self.assertEqual(next(item for item in self.store.devices() if item["id"] == "203-hvac")["status"], "offline")
        self.store.recover_case("gateway_offline")
        self.assertEqual(next(item for item in self.store.devices() if item["id"] == "203-gateway")["status"], "online")
        replay = next(message for message in self.store.mqtt.recent() if message["ack_state"] == "replayed")
        self.assertIn("replayed", replay)
        self.assertTrue(replay["replayed"])

        self.store.reset_demo()
        self.store.trigger_case("occupancy_mismatch")
        mismatch_room = self.store.rooms_by_id()[202]
        self.assertEqual(mismatch_room["status"], "attention")
        self.assertEqual(mismatch_room["occupancy"], "vacant")
        self.assertEqual(self.store.operation_jobs()[0]["state"], "blocked")
        self.store.recover_case("occupancy_mismatch")
        self.assertEqual(self.store.rooms_by_id()[202]["occupancy"], "vacant")

        self.store.reset_demo()
        self.store.trigger_case("water_leak")
        leak = next(item for item in self.store.devices() if item["id"] == "201-leak")
        self.assertTrue(leak["state"]["twin"]["reported"]["leak"])
        self.store.recover_case("water_leak", role="admin", confirm_token="CONFIRM")
        valve = next(item for item in self.store.devices() if item["id"] == "201-valve")
        self.assertEqual(valve["state"]["twin"]["reported"]["valve"], "closed")
        self.assertTrue(any(message["payload"].get("action") == "valve_close" for message in self.store.mqtt.recent()))

        self.store.reset_demo()
        baseline_total = self.store.energy()["totals"]["electricity"]
        self.store.trigger_case("energy_spike")
        abnormal = self.store.energy()
        self.assertGreater(abnormal["totals"]["electricity"], baseline_total)
        self.assertTrue(abnormal["anomalies"])
        self.store.recover_case("energy_spike")
        restored = self.store.energy()
        self.assertEqual(restored["totals"]["electricity"], baseline_total)
        self.assertTrue(any(event["metadata"].get("case_id") == "energy_spike" for event in self.store.events()))

    def test_view_models_expose_queue_cases_anomalies_ai_safety_and_device_lab(self):
        self.store.trigger_case("energy_spike")

        dashboard = self.store.dashboard()
        energy = self.store.energy()
        answer = self.store.ai_assistant("활성 케이스 대응")
        lab = self.store.device_lab()

        self.assertEqual(dashboard["kpis"]["cases_active"], 1)
        self.assertEqual(dashboard["kpis"]["jobs_open"], 1)
        self.assertTrue(all("devices" in room for room in dashboard["rooms"]))
        self.assertTrue(energy["anomalies"])
        self.assertGreater(answer["confidence"], 0)
        self.assertTrue(answer["tool_plan"])
        self.assertTrue(answer["safety_decisions"])
        self.assertEqual(answer["active_cases"][0]["id"], "energy_spike")
        self.assertEqual(len(lab["devices"]), len(self.store.devices()))
        self.assertTrue(lab["protocols"])
        self.assertTrue(lab["validation_summary"])
        self.assertTrue(lab["mqtt"])

    def test_parallel_reset_and_dashboard_reads_are_serialized(self):
        def operation(index):
            return self.store.reset_demo() if index % 4 == 0 else self.store.dashboard()["kpis"]["rooms_total"]

        with ThreadPoolExecutor(max_workers=8) as executor:
            results = list(executor.map(operation, range(40)))

        self.assertEqual(len(results), 40)
        self.assertTrue(all(result["rooms"] == 6 if isinstance(result, dict) else result == 6 for result in results))
        self.assertEqual(len(self.store.rooms()), 6)

    def test_mutation_snapshot_keeps_reset_result_free_of_interleaved_case_state(self):
        mutate_and_snapshot = getattr(self.store, "mutate_and_snapshot", None)
        self.assertIsNotNone(
            mutate_and_snapshot,
            "store mutations need one lock-scoped result/dashboard operation",
        )
        reset_paused = Barrier(2)
        continue_reset = Event()
        case_attempting = Event()

        def paused_reset():
            data = self.store.reset_demo()
            reset_paused.wait(timeout=2)
            if not continue_reset.wait(timeout=2):
                raise AssertionError("reset test barrier timed out")
            return data

        def case_request():
            case_attempting.set()
            return mutate_and_snapshot(self.store.trigger_case, "energy_spike")

        with ThreadPoolExecutor(max_workers=2) as executor:
            reset_future = executor.submit(mutate_and_snapshot, paused_reset)
            reset_paused.wait(timeout=2)
            case_future = executor.submit(case_request)
            self.assertTrue(case_attempting.wait(timeout=2))
            continue_reset.set()
            reset_response = reset_future.result(timeout=2)
            case_response = case_future.result(timeout=2)

        self.assertEqual(reset_response["dashboard"]["active_cases"], [])
        self.assertEqual(reset_response["dashboard"]["operation_jobs"], [])
        self.assertEqual(reset_response["dashboard"]["kpis"]["cases_active"], 0)
        self.assertEqual(case_response["data"]["state"], "active")


if __name__ == "__main__":
    unittest.main()
