import unittest

from domain import HospitalityStore


class ScenarioTests(unittest.TestCase):
    def test_named_steps_return_progress_for_presenter(self):
        store = HospitalityStore(":memory:")
        self.addCleanup(store.close)
        steps = ["reset", "reservation", "door", "checkin", "incident", "analyze", "control", "checkout"]

        results = [
            store.run_demo_step(
                step,
                **(
                    {"role": "admin", "confirm_token": "CONFIRM"}
                    if step == "control"
                    else ({"role": "admin"} if step == "door" else {})
                ),
            )
            for step in steps
        ]

        self.assertEqual([result["step"] for result in results], steps)
        self.assertIn("숫자", results[2]["message"])
        self.assertNotIn("QR", results[2]["message"])
        self.assertEqual(results[-1]["progress"], 100)
        self.assertEqual(results[-1]["status"], "completed")

    def test_presenter_control_requires_admin_and_exact_confirmation_before_advancing(self):
        store = HospitalityStore(":memory:")
        self.addCleanup(store.close)
        for step in ("reset", "reservation", "door", "checkin", "incident", "analyze"):
            store.run_demo_step(step, **({"role": "admin"} if step == "door" else {}))
        before = store.dashboard()["scenario"]
        before_control_events = sum(event["kind"] == "control" for event in store.events())

        for role in ("operator", "partner"):
            with self.subTest(role=role):
                expected_error = "조회 전용" if role == "partner" else "관리자 역할"
                with self.assertRaisesRegex(PermissionError, expected_error):
                    store.run_demo_step("control", role=role, confirm_token="CONFIRM")
                self.assertEqual(store.dashboard()["scenario"], before)
                self.assertEqual(sum(event["kind"] == "control" for event in store.events()), before_control_events)

        for confirm_token in (None, "confirm", "CONFIRM "):
            with self.subTest(confirm_token=confirm_token):
                with self.assertRaisesRegex(ValueError, "확인 토큰"):
                    store.run_demo_step("control", role="admin", confirm_token=confirm_token)
                self.assertEqual(store.dashboard()["scenario"], before)
                self.assertEqual(sum(event["kind"] == "control" for event in store.events()), before_control_events)

        result = store.run_demo_step("control", role="admin", confirm_token="CONFIRM")

        self.assertEqual(result["step"], "control")
        self.assertEqual(result["progress"], 75)
        self.assertEqual(sum(event["kind"] == "control" for event in store.events()), before_control_events + 1)

    def test_presenter_door_step_requires_administrator_before_advancing(self):
        for role in ("operator", "partner"):
            with self.subTest(role=role):
                store = HospitalityStore(":memory:")
                try:
                    store.run_demo_step("reset")
                    store.run_demo_step("reservation")
                    before = store.dashboard()["scenario"]
                    expected_error = "조회 전용" if role == "partner" else "관리자 역할"
                    with self.assertRaisesRegex(PermissionError, expected_error):
                        store.run_demo_step("door", role=role)
                    self.assertEqual(store.dashboard()["scenario"], before)
                finally:
                    store.close()

        store = HospitalityStore(":memory:")
        self.addCleanup(store.close)
        store.run_demo_step("reset")
        store.run_demo_step("reservation")
        result = store.run_demo_step("door", role="admin")
        self.assertEqual(result["step"], "door")
        self.assertTrue(result["data"]["door_code"])

    def test_partner_cannot_run_any_persistent_presenter_step(self):
        steps = ("reset", "reservation", "door", "checkin", "incident", "analyze", "control", "checkout")
        for target_index, step in enumerate(steps):
            with self.subTest(step=step):
                store = HospitalityStore(":memory:")
                try:
                    for predecessor in steps[:target_index]:
                        options = {"role": "admin"} if predecessor == "door" else {}
                        if predecessor == "control":
                            options = {"role": "admin", "confirm_token": "CONFIRM"}
                        store.run_demo_step(predecessor, **options)
                    before = store.dashboard()
                    with self.assertRaisesRegex(PermissionError, "조회 전용"):
                        store.run_demo_step(step, role="partner", confirm_token="CONFIRM")
                    self.assertEqual(store.dashboard(), before)
                finally:
                    store.close()

    def test_presenter_steps_reject_out_of_order_execution(self):
        store = HospitalityStore(":memory:")
        self.addCleanup(store.close)

        with self.assertRaises(ValueError):
            store.run_demo_step("checkin")

        self.assertEqual(store.dashboard()["scenario"]["step"], "reset")

    def test_each_unusual_case_can_be_replayed_after_reset(self):
        store = HospitalityStore(":memory:")
        self.addCleanup(store.close)

        for case_id in (
            "duplicate_booking",
            "door_timeout",
            "gateway_offline",
            "occupancy_mismatch",
            "water_leak",
            "energy_spike",
        ):
            with self.subTest(case_id=case_id):
                store.reset_demo()
                self.assertEqual(store.trigger_case(case_id)["state"], "active")
                recovery_options = {"role": "admin", "confirm_token": "CONFIRM"} if case_id == "water_leak" else {}
                self.assertEqual(store.recover_case(case_id, **recovery_options)["state"], "recovered")


if __name__ == "__main__":
    unittest.main()
