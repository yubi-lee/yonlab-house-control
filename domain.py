import copy
import hashlib
import json
import sqlite3
import threading
from datetime import datetime, timedelta, timezone
from functools import wraps

from mqtt_simulator import MQTTSimulator, compact_json, now_iso


def synchronized(method):
    @wraps(method)
    def guarded(self, *args, **kwargs):
        with self._lock:
            return method(self, *args, **kwargs)

    return guarded


def atomic_mutation(method):
    @wraps(method)
    def transactional(self, *args, **kwargs):
        with self._lock:
            savepoint = f"atomic_{method.__name__}"
            runtime_snapshot = self._runtime_snapshot()
            self.conn.execute(f"SAVEPOINT {savepoint}")
            try:
                result = method(self, *args, **kwargs)
            except BaseException:
                self.conn.execute(f"ROLLBACK TO {savepoint}")
                self.conn.execute(f"RELEASE {savepoint}")
                self._restore_runtime_snapshot(runtime_snapshot)
                raise
            self.conn.execute(f"RELEASE {savepoint}")
            return result

    return transactional


class HospitalityStore:
    """SQLite-backed operating model for the proposal demonstration MVP."""

    CONTROL_ROLES = {"admin", "operator"}
    HIGH_RISK_ACTIONS = {"cooling_on", "door_unlock", "power_cycle"}
    ACTION_TYPES = {
        "cooling_on": {"hvac"},
        "light_off": {"light"},
        "door_unlock": {"door_lock"},
        "power_cycle": {"hvac", "gateway"},
    }
    CASES = (
        {"id": "duplicate_booking", "title": "Duplicate OTA booking", "severity": "high", "affected_screens": ["reservations", "integrations", "events"]},
        {"id": "door_timeout", "title": "Door-lock timeout", "severity": "high", "affected_screens": ["reservations", "integrations", "events"]},
        {"id": "gateway_offline", "title": "Gateway offline", "severity": "critical", "affected_screens": ["devices", "integrations", "events"]},
        {"id": "occupancy_mismatch", "title": "Occupancy mismatch", "severity": "high", "affected_screens": ["rooms", "events", "ai"]},
        {"id": "water_leak", "title": "Water leak", "severity": "critical", "affected_screens": ["rooms", "devices", "energy", "events"]},
        {"id": "energy_spike", "title": "Energy spike", "severity": "high", "affected_screens": ["energy", "rooms", "ai"]},
    )

    def __init__(self, db_path=":memory:"):
        self.db_path = db_path
        self._lock = threading.RLock()
        self.conn = sqlite3.connect(db_path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.mqtt = MQTTSimulator(self._lock)
        self._scenario = {"step": "reset", "progress": 0, "status": "ready"}
        self._case_states = {case["id"]: "ready" for case in self.CASES}
        self._setup_schema()
        self.reset_demo()

    def _runtime_snapshot(self):
        attributes = {}
        for name in ("_case_states", "_scenario", "demo_reservation_id", "demo_room_id"):
            if hasattr(self, name):
                attributes[name] = copy.deepcopy(getattr(self, name))
        return {"attributes": attributes, "mqtt": self.mqtt.snapshot()}

    def _restore_runtime_snapshot(self, snapshot):
        for name in ("_case_states", "_scenario", "demo_reservation_id", "demo_room_id"):
            if name in snapshot["attributes"]:
                setattr(self, name, copy.deepcopy(snapshot["attributes"][name]))
            elif hasattr(self, name):
                delattr(self, name)
        self.mqtt.restore(snapshot["mqtt"])

    def _setup_schema(self):
        self.conn.executescript(
            """
            PRAGMA foreign_keys = ON;
            CREATE TABLE IF NOT EXISTS rooms (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                floor INTEGER NOT NULL,
                room_type TEXT NOT NULL,
                status TEXT NOT NULL,
                occupancy TEXT NOT NULL,
                temperature REAL NOT NULL,
                humidity REAL NOT NULL,
                power_kw REAL NOT NULL,
                energy_today REAL NOT NULL,
                open_issues INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS devices (
                id TEXT PRIMARY KEY,
                room_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                type TEXT NOT NULL,
                status TEXT NOT NULL,
                battery INTEGER NOT NULL,
                signal INTEGER NOT NULL,
                protocol TEXT NOT NULL,
                state TEXT NOT NULL,
                FOREIGN KEY(room_id) REFERENCES rooms(id)
            );
            CREATE TABLE IF NOT EXISTS reservations (
                id INTEGER PRIMARY KEY,
                guest TEXT NOT NULL,
                room_id INTEGER NOT NULL,
                checkin TEXT NOT NULL,
                checkout TEXT NOT NULL,
                status TEXT NOT NULL,
                source TEXT NOT NULL,
                door_code TEXT,
                door_code_valid_until TEXT,
                FOREIGN KEY(room_id) REFERENCES rooms(id)
            );
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                kind TEXT NOT NULL,
                severity TEXT NOT NULL,
                room_id INTEGER,
                message TEXT NOT NULL,
                actor TEXT NOT NULL,
                result TEXT NOT NULL,
                metadata TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS energy_points (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                room_id INTEGER NOT NULL,
                captured_at TEXT NOT NULL,
                electricity REAL NOT NULL,
                gas REAL NOT NULL,
                water REAL NOT NULL,
                FOREIGN KEY(room_id) REFERENCES rooms(id)
            );
            CREATE TABLE IF NOT EXISTS integrations (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                category TEXT NOT NULL,
                status TEXT NOT NULL,
                latency_ms INTEGER NOT NULL,
                last_sync TEXT NOT NULL,
                mode TEXT NOT NULL,
                retry_count INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS operation_jobs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                category TEXT NOT NULL,
                target TEXT NOT NULL,
                state TEXT NOT NULL,
                attempts INTEGER NOT NULL DEFAULT 0,
                correlation_id TEXT NOT NULL,
                summary TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            """
        )
        self.conn.commit()

    @staticmethod
    def _twin_state(device_type, firmware, reported, desired=None, validation="passed"):
        stamp = now_iso()
        return compact_json(
            {
                "profile": {
                    "name": f"{device_type}-demo-v1",
                    "version": "1.0",
                    "provenance": "DEMONSTRATOR",
                    "hardware_claim": "simulated profile; no live hardware",
                },
                "firmware": firmware,
                "last_seen": stamp,
                "twin": {"desired": desired or dict(reported), "reported": dict(reported)},
                "validation": {
                    "status": validation,
                    "suite": "deterministic-simulator",
                    "checked_at": stamp,
                },
                "runtime": {"adapter": "local", "mode": "SIMULATED"},
            }
        )

    @atomic_mutation
    def reset_demo(self):
        for table in (
            "energy_points", "events", "reservations", "devices", "rooms",
            "integrations", "operation_jobs",
        ):
            self.conn.execute(f"DELETE FROM {table}")
        rooms = [
            (101, "A동 101호", 1, "스탠다드", "occupied", "occupied", 22.4, 46.0, 1.8, 12.6, 0),
            (102, "A동 102호", 1, "스탠다드", "ready", "vacant", 21.1, 43.0, 0.8, 6.2, 0),
            (103, "A동 103호", 1, "디럭스", "occupied", "occupied", 23.2, 48.0, 2.1, 15.8, 0),
            (201, "B동 201호", 2, "스위트", "cleaning", "vacant", 20.3, 50.0, 0.6, 7.4, 1),
            (202, "B동 202호", 2, "스탠다드", "ready", "vacant", 21.6, 44.0, 0.7, 5.7, 0),
            (203, "B동 203호", 2, "디럭스", "ready", "vacant", 21.8, 45.0, 0.9, 8.1, 0),
        ]
        self.conn.executemany(
            "INSERT INTO rooms VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", rooms
        )
        device_rows = []
        profiles = (
            ("hvac", "냉난방기", "MQTT", 100, 93, "3.4.1", {"power": "on", "mode": "auto", "setpoint": 22}),
            ("light", "객실 조명", "Matter", 100, 97, "2.1.0", {"power": "on", "brightness": 72}),
            ("lock", "스마트 도어락", "Tuya", 84, 90, "5.8.2", {"locked": True}),
            ("sensor", "환경 센서", "Zigbee", 72, 88, "1.9.0", {"co2": 612, "motion": True}),
            ("meter", "스마트 미터", "Modbus", 100, 95, "4.0.3", {"power_kw": 1.2}),
            ("mmwave", "재실 mmWave 센서", "BLE", 91, 86, "1.3.5", {"presence": False}),
            ("leak", "누수 센서", "Zigbee", 96, 92, "2.0.1", {"leak": False}),
            ("valve", "스마트 밸브", "MQTT", 100, 94, "3.0.0", {"valve": "open"}),
            ("gateway", "객실 엣지 게이트웨이", "MQTT", 100, 99, "6.2.0", {"connected": True, "queue_depth": 0}),
            ("camera", "공용부 엣지 카메라 프로필", "RTSP/ONVIF", 100, 89, "7.1.4", {"stream": "profile-only", "recording": False}),
        )
        type_names = {"lock": "door_lock", "sensor": "sensor", "meter": "smart_meter", "mmwave": "occupancy_sensor", "leak": "leak_sensor", "valve": "smart_valve", "gateway": "gateway", "camera": "edge_camera"}
        for room_id, _room_name, *_ in rooms:
            for suffix, name, protocol, battery, signal, firmware, reported in profiles:
                device_type = type_names.get(suffix, suffix)
                device_rows.append(
                    (
                        f"{room_id}-{suffix}", room_id, name, device_type, "online", battery,
                        signal, protocol, self._twin_state(device_type, firmware, reported),
                    )
                )
        self.conn.executemany("INSERT INTO devices VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", device_rows)

        today = datetime.now(timezone.utc).date()
        reservations = [
            (1001, "김**", 203, str(today + timedelta(days=1)), str(today + timedelta(days=3)), "pending", "CMS", None, None),
            (1002, "이**", 101, str(today), str(today + timedelta(days=2)), "checked_in", "PMS", "731204", (today + timedelta(days=1)).isoformat() + "T05:00:00+00:00"),
            (1003, "박**", 102, str(today + timedelta(days=2)), str(today + timedelta(days=4)), "confirmed", "OTA/CMS", "184920", (today + timedelta(days=3)).isoformat() + "T05:00:00+00:00"),
        ]
        self.conn.executemany("INSERT INTO reservations VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", reservations)

        now = now_iso()
        integration_rows = [
            ("pms", "PMS Layer 1", "예약·객실", "healthy", 82, now, "SIMULATED", 0),
            ("cms", "CMS 동기화 미들웨어", "예약채널", "healthy", 118, now, "SIMULATED", 0),
            ("tuya", "Tuya Cloud", "IoT·도어락", "healthy", 146, now, "ADAPTER READY", 0),
            ("legacy-door", "레거시 도어락", "도어락 제어", "attention", 311, now, "ADAPTER READY", 1),
            ("mqtt", "MQTT 메시징", "실시간 통신", "healthy", 4, now, "LOCAL SIMULATOR", 0),
        ]
        self.conn.executemany("INSERT INTO integrations VALUES (?, ?, ?, ?, ?, ?, ?, ?)", integration_rows)

        for index, room in enumerate(rooms):
            for offset in range(6):
                captured = f"2026-08-01T{8 + offset * 2:02d}:00:00+09:00"
                self.conn.execute(
                    "INSERT INTO energy_points(room_id, captured_at, electricity, gas, water) VALUES (?, ?, ?, ?, ?)",
                    (room[0], captured, round(0.42 + index * 0.07 + offset * 0.04, 2), round(0.04 + index * 0.005, 3), round(0.08 + index * 0.01 + offset * 0.01, 2)),
                )
        self._record_event("system", "info", None, "데모 운영 데이터가 초기화되었습니다.", "system", "success", {"mode": "presenter"})
        self._record_event("sync", "info", None, "PMS·CMS·IoT 기준 데이터 정합성 확인 완료", "sync-worker", "success", {"correlation_id": "SYNC-DEMO-001"})
        self.mqtt.clear()
        self._case_states = {case["id"]: "ready" for case in self.CASES}
        self._scenario = {"step": "reset", "progress": 0, "status": "ready"}
        self.demo_reservation_id = 1001
        self.demo_room_id = 203
        return {"rooms": len(rooms), "devices": len(device_rows), "reservations": len(reservations), "mode": "DEMO RESET"}

    def _record_event(self, kind, severity, room_id, message, actor, result, metadata=None):
        cursor = self.conn.execute(
            "INSERT INTO events(kind, severity, room_id, message, actor, result, metadata, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (kind, severity, room_id, message, actor, result, compact_json(metadata or {}), now_iso()),
        )
        return cursor.lastrowid

    @staticmethod
    def _dict(row):
        return dict(row) if row is not None else None

    def _rows(self, query, params=()):
        return [dict(row) for row in self.conn.execute(query, params).fetchall()]

    @synchronized
    def mutate_and_snapshot(self, mutation, *args, **kwargs):
        data = mutation(*args, **kwargs)
        return {"data": data, "dashboard": self.dashboard()}

    @synchronized
    def rooms(self):
        result = []
        for room in self._rows("SELECT * FROM rooms ORDER BY id"):
            room["devices"] = self.devices(room["id"])
            result.append(room)
        return result

    @synchronized
    def rooms_by_id(self):
        return {room["id"]: room for room in self.rooms()}

    @synchronized
    def devices(self, room_id=None):
        if room_id is None:
            rows = self._rows("SELECT * FROM devices ORDER BY room_id, id")
        else:
            rows = self._rows("SELECT * FROM devices WHERE room_id = ? ORDER BY id", (room_id,))
        for row in rows:
            row["state"] = json.loads(row["state"])
        return rows

    @synchronized
    def reservations(self):
        rows = self._rows(
            """
            SELECT r.*, rooms.name AS room_name, rooms.status AS room_status
            FROM reservations r JOIN rooms ON rooms.id = r.room_id ORDER BY r.id
            """
        )
        for row in rows:
            row["door_status"] = "발급됨" if row["door_code"] else "미발급"
        return rows

    def _reservation(self, reservation_id):
        row = self.conn.execute("SELECT * FROM reservations WHERE id = ?", (reservation_id,)).fetchone()
        if row is None:
            raise KeyError(f"reservation {reservation_id} not found")
        return self._dict(row)

    def _room(self, room_id):
        row = self.conn.execute("SELECT * FROM rooms WHERE id = ?", (room_id,)).fetchone()
        if row is None:
            raise KeyError(f"room {room_id} not found")
        return self._dict(row)

    @synchronized
    def confirm_reservation(self, reservation_id):
        reservation = self._reservation(reservation_id)
        if reservation["status"] != "pending":
            raise ValueError("예약 상태에서는 확정할 수 없습니다.")
        self.conn.execute("UPDATE reservations SET status = 'confirmed' WHERE id = ?", (reservation_id,))
        self._record_event("reservation", "info", reservation["room_id"], "CMS 예약 확정 및 PMS 객실 상태 동기화", "operator", "success", {"reservation_id": reservation_id})
        self.conn.commit()
        return self._reservation(reservation_id)

    @synchronized
    def issue_door_code(self, reservation_id):
        reservation = self._reservation(reservation_id)
        if reservation["status"] != "confirmed":
            raise ValueError("확정 예약에만 도어락을 발급할 수 있습니다.")
        if self._case_states["door_timeout"] == "active":
            raise ValueError("도어락 타임아웃 복구 전에는 자격 증명 발급이 보류됩니다. 프런트 수동 키 fallback을 사용하세요.")
        digest = hashlib.sha256(str(reservation_id).encode()).hexdigest()
        code = str(int(digest[:8], 16) % 900000 + 100000)
        valid_until = f"{reservation['checkout']}T05:00:00+00:00"
        self.conn.execute(
            "UPDATE reservations SET door_code = ?, door_code_valid_until = ? WHERE id = ?",
            (code, valid_until, reservation_id),
        )
        self._record_event("door_code", "info", reservation["room_id"], "CMS 예약 이벤트로 임시 도어락 비밀번호 발급", "door-service", "success", {"reservation_id": reservation_id, "valid_until": valid_until})
        self.conn.commit()
        return self._reservation(reservation_id)

    @synchronized
    def check_in(self, reservation_id):
        reservation = self._reservation(reservation_id)
        if reservation["status"] not in {"confirmed", "checked_in"}:
            raise ValueError("확정된 예약만 체크인할 수 있습니다.")
        if not reservation["door_code"]:
            raise ValueError("체크인 전에 도어락 발급이 필요합니다.")
        if reservation["status"] == "checked_in":
            return reservation
        self.conn.execute("UPDATE reservations SET status = 'checked_in' WHERE id = ?", (reservation_id,))
        self.conn.execute(
            "UPDATE rooms SET status = 'occupied', occupancy = 'occupied', open_issues = 0 WHERE id = ?",
            (reservation["room_id"],),
        )
        self._record_event("checkin", "info", reservation["room_id"], "체크인 완료: 객실 재실 상태와 도어락 권한을 활성화했습니다.", "operator", "success", {"reservation_id": reservation_id})
        self.conn.commit()
        return self._reservation(reservation_id)

    @synchronized
    def check_out(self, reservation_id):
        reservation = self._reservation(reservation_id)
        if reservation["status"] != "checked_in":
            raise ValueError("체크인 상태의 예약만 체크아웃할 수 있습니다.")
        self.conn.execute(
            "UPDATE reservations SET status = 'checked_out', door_code = NULL, door_code_valid_until = NULL WHERE id = ?",
            (reservation_id,),
        )
        self.conn.execute(
            "UPDATE rooms SET status = 'cleaning', occupancy = 'vacant', open_issues = 0 WHERE id = ?",
            (reservation["room_id"],),
        )
        self._record_event("checkout", "info", reservation["room_id"], "체크아웃 완료: 도어락 권한 만료 및 객실 정비 상태 전환", "operator", "success", {"reservation_id": reservation_id})
        self.conn.commit()
        return self._reservation(reservation_id)

    @synchronized
    def simulate_incident(self, room_id, kind="temperature"):
        room = self._room(room_id)
        correlation_id = f"INCIDENT-{room_id}-{kind.replace('_', '-').upper()}-001"
        if kind == "temperature":
            payload = {"room_id": room_id, "temperature": 29.7, "humidity": 54.0, "signal": "threshold_exceeded"}
            message = "객실 온도가 임계값을 초과했습니다. 냉난방 장치 점검이 필요합니다."
        else:
            payload = {"room_id": room_id, "signal": "device_offline", "device": "hvac"}
            message = "냉난방 장치가 오프라인 상태로 전환되었습니다."
        topic = f"hotel/room/{room_id}/telemetry"
        mqtt_message = self.mqtt.publish(
            topic,
            payload,
            "device→server",
            qos=2,
            correlation_id=correlation_id,
        )
        self.conn.execute("UPDATE rooms SET status = 'attention', temperature = ?, humidity = ?, open_issues = open_issues + 1 WHERE id = ?", (payload.get("temperature", room["temperature"]), payload.get("humidity", room["humidity"]), room_id))
        self._record_event(
            "incident",
            "critical",
            room_id,
            message,
            "mqtt-gateway",
            "open",
            {
                "topic": topic,
                "payload": payload,
                "message_id": mqtt_message["id"],
                "correlation_id": correlation_id,
            },
        )
        self.conn.commit()
        return {**mqtt_message, "room_id": room_id, "kind": kind, "message": message}

    @synchronized
    def control_device(self, room_id, device_id, action, role="operator", confirm_token=None):
        if role not in self.CONTROL_ROLES:
            raise PermissionError("현재 역할에는 객실 제어 권한이 없습니다.")
        if action in self.HIGH_RISK_ACTIONS and confirm_token != "CONFIRM":
            raise ValueError("위험 명령은 이중 확인이 필요합니다. confirmation token을 전달하세요.")
        if action == "door_unlock" and role != "admin":
            raise PermissionError("도어락 원격 해제는 관리자 역할만 실행할 수 있습니다.")
        device_row = self.conn.execute("SELECT * FROM devices WHERE id = ? AND room_id = ?", (device_id, room_id)).fetchone()
        if device_row is None:
            raise KeyError("device not found")
        device = self._dict(device_row)
        if device["type"] not in self.ACTION_TYPES.get(action, set()):
            raise ValueError("장치 유형과 제어 명령이 호환되지 않습니다.")
        state = json.loads(device["state"])
        desired = state["twin"]["desired"]
        reported = state["twin"]["reported"]
        if action == "cooling_on":
            desired.update({"power": "on", "mode": "cool", "setpoint": 22})
            reported.update({"power": "on", "mode": "cool", "setpoint": 22})
            room = self._room(room_id)
            matching_incident = None
            for incident in self._rows(
                "SELECT id, metadata FROM events WHERE room_id = ? AND kind = 'incident' AND result = 'open' ORDER BY id DESC",
                (room_id,),
            ):
                payload = json.loads(incident["metadata"]).get("payload", {})
                if payload.get("signal") == "threshold_exceeded" or payload.get("device") == "hvac":
                    matching_incident = incident
                    break
            if matching_incident:
                remaining_issues = max(room["open_issues"] - 1, 0)
                if remaining_issues:
                    next_status = room["status"]
                else:
                    next_status = "ready" if room["occupancy"] == "vacant" else "occupied"
                self.conn.execute(
                    "UPDATE rooms SET status = ?, temperature = 23.4, open_issues = ? WHERE id = ?",
                    (next_status, remaining_issues, room_id),
                )
                self.conn.execute("UPDATE events SET result = 'resolved' WHERE id = ?", (matching_incident["id"],))
        elif action == "light_off":
            desired.update({"power": "off", "brightness": 0})
            reported.update({"power": "off", "brightness": 0})
        elif action == "door_unlock":
            desired.update({"locked": False})
            reported.update({"locked": False})
        elif action == "power_cycle":
            desired.update({"power": "restarting"})
            reported.update({"power": "restarting"})
        else:
            raise ValueError(f"지원하지 않는 제어 명령입니다: {action}")
        self.conn.execute("UPDATE devices SET status = 'online', state = ? WHERE id = ?", (compact_json(state), device_id))
        topic = f"hotel/room/{room_id}/device/{device_id}/command"
        mqtt_message = self.mqtt.publish(topic, {"action": action, "requester_role": role}, "server→device", qos=2)
        self._record_event("control", "info", room_id, f"원격 제어 실행: {device['name']} / {action}", role, "accepted", {"device_id": device_id, "topic": topic, "message_id": mqtt_message["id"], "confirmation": bool(confirm_token)})
        self.conn.commit()
        return {"result": "accepted", "action": action, "device_id": device_id, "topic": topic, "message": mqtt_message}

    def _case_definition(self, case_id):
        case = next((item for item in self.CASES if item["id"] == case_id), None)
        if case is None:
            raise KeyError(f"case {case_id} not found")
        return case

    @staticmethod
    def _case_correlation(case_id):
        return f"CASE-{case_id.replace('_', '-').upper()}-001"

    def _create_job(self, category, target, state, attempts, correlation_id, summary):
        cursor = self.conn.execute(
            "INSERT INTO operation_jobs(category, target, state, attempts, correlation_id, summary, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (category, target, state, attempts, correlation_id, summary, now_iso()),
        )
        return cursor.lastrowid

    def _finish_job(self, correlation_id, state="completed"):
        self.conn.execute(
            "UPDATE operation_jobs SET state = ?, attempts = attempts + 1, updated_at = ? WHERE correlation_id = ?",
            (state, now_iso(), correlation_id),
        )

    def _set_reported(self, device_id, values, desired=None):
        row = self.conn.execute("SELECT state FROM devices WHERE id = ?", (device_id,)).fetchone()
        if row is None:
            raise KeyError(f"device {device_id} not found")
        state = json.loads(row["state"])
        state["twin"]["reported"].update(values)
        if desired is not None:
            state["twin"]["desired"].update(desired)
        state["last_seen"] = now_iso()
        self.conn.execute("UPDATE devices SET state = ? WHERE id = ?", (compact_json(state), device_id))

    @synchronized
    def operation_jobs(self, limit=50):
        safe_limit = max(1, min(int(limit), 50))
        return self._rows("SELECT * FROM operation_jobs ORDER BY id DESC LIMIT ?", (safe_limit,))

    @synchronized
    def case_catalog(self):
        result = []
        for definition in self.CASES:
            case_id = definition["id"]
            result.append(
                {
                    **definition,
                    "state": self._case_states[case_id],
                    "correlation_id": self._case_correlation(case_id),
                }
            )
        return result

    @atomic_mutation
    def trigger_case(self, case_id):
        definition = self._case_definition(case_id)
        if self._case_states[case_id] != "ready":
            raise ValueError("ready 상태의 케이스만 활성화할 수 있습니다.")
        correlation_id = self._case_correlation(case_id)
        case_evidence = {}

        if case_id == "duplicate_booking":
            source = self._reservation(1003)
            self.conn.execute(
                "INSERT INTO reservations VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (2001, "중복 OTA 예약", source["room_id"], source["checkin"], source["checkout"], "conflict", "OTA DUPLICATE", None, None),
            )
            self.conn.execute("UPDATE integrations SET status = 'attention', retry_count = retry_count + 1 WHERE id = 'cms'")
            self._create_job("reconciliation", "reservation:2001", "queued", 1, correlation_id, "중복 OTA 예약 충돌 조정")
        elif case_id == "door_timeout":
            self.conn.execute("UPDATE integrations SET status = 'attention', retry_count = 3 WHERE id = 'legacy-door'")
            self.mqtt.publish("hotel/access/legacy-door/timeout", {"reservation_id": 1001, "result": "timeout"}, "adapter→server", qos=2, correlation_id=correlation_id, ack_state="timeout", retry_count=3)
            self._create_job("access_retry", "reservation:1001", "queued", 3, correlation_id, "도어락 발급 보류 · front_desk_manual_key fallback · 재시도")
            case_evidence = {"access_state": "held", "fallback": "front_desk_manual_key", "retry_count": 3}
        elif case_id == "gateway_offline":
            self.conn.execute("UPDATE devices SET status = 'offline' WHERE id IN ('203-gateway', '203-hvac')")
            self.conn.execute("UPDATE integrations SET status = 'attention', retry_count = 1 WHERE id = 'mqtt'")
            self._set_reported("203-gateway", {"connected": False, "queue_depth": 1})
            self.mqtt.publish("hotel/room/203/gateway/status", {"status": "offline", "last_will": True}, qos=2, correlation_id=correlation_id, ack_state="queued", retained=True, retry_count=1)
            self._create_job("store_forward", "203-gateway", "queued", 1, correlation_id, "게이트웨이 복구 후 명령 재생")
        elif case_id == "occupancy_mismatch":
            self._set_reported("202-mmwave", {"presence": True})
            self.conn.execute("UPDATE rooms SET status = 'attention', open_issues = open_issues + 1 WHERE id = 202")
            self._create_job("human_review", "room:202", "blocked", 0, correlation_id, "재실 근거 불일치로 자동화 차단")
        elif case_id == "water_leak":
            self._set_reported("201-leak", {"leak": True})
            self.conn.execute("UPDATE rooms SET status = 'attention', open_issues = open_issues + 1 WHERE id = 201")
            self.conn.execute(
                "INSERT INTO energy_points(room_id, captured_at, electricity, gas, water) VALUES (201, ?, 0.0, 0.0, 3.2)",
                ("2026-08-01T20:30:00+09:00",),
            )
            self.mqtt.publish("hotel/room/201/water/leak", {"leak": True, "water_flow": "abnormal"}, qos=2, correlation_id=correlation_id, ack_state="observed", retained=True)
            self._create_job("safety_command", "201-valve", "awaiting_admin", 0, correlation_id, "관리자 승인 후 밸브 차단")
        else:
            self.conn.execute(
                "INSERT INTO energy_points(room_id, captured_at, electricity, gas, water) VALUES (103, ?, 8.8, 0.045, 0.11)",
                ("2026-08-01T21:00:00+09:00",),
            )
            self.conn.execute("UPDATE rooms SET status = 'attention', power_kw = 8.8, open_issues = open_issues + 1 WHERE id = 103")
            self.mqtt.publish("hotel/room/103/energy", {"electricity": 8.8, "marker": "anomaly"}, qos=1, correlation_id=correlation_id, ack_state="observed")
            self._create_job("anomaly_review", "room:103", "investigating", 0, correlation_id, "에너지 급증 원인 확인")

        self._case_states[case_id] = "active"
        self._record_event(
            "unusual_case", definition["severity"], None,
            f"케이스 활성화: {definition['title']}", "scenario-lab", "open",
            {"case_id": case_id, "correlation_id": correlation_id, "transition": "ready→active", **case_evidence},
        )
        return next(case for case in self.case_catalog() if case["id"] == case_id)

    @atomic_mutation
    def recover_case(self, case_id, role="operator", confirm_token=None):
        definition = self._case_definition(case_id)
        if self._case_states[case_id] != "active":
            raise ValueError("active 상태의 케이스만 복구할 수 있습니다.")
        if case_id == "water_leak":
            if role != "admin":
                raise PermissionError("누수 밸브 차단은 관리자 역할만 실행할 수 있습니다.")
            if confirm_token != "CONFIRM":
                raise ValueError("누수 밸브 차단은 이중 확인이 필요합니다. confirmation token을 전달하세요.")
        correlation_id = self._case_correlation(case_id)
        job_state = "completed"

        if case_id == "duplicate_booking":
            self.conn.execute("UPDATE reservations SET status = 'cancelled' WHERE id = 2001")
            self.conn.execute("UPDATE integrations SET status = 'healthy', retry_count = 0 WHERE id = 'cms'")
        elif case_id == "door_timeout":
            self.conn.execute("UPDATE integrations SET status = 'healthy', retry_count = 0 WHERE id = 'legacy-door'")
            self.mqtt.publish("hotel/access/legacy-door/ack", {"reservation_id": 1001, "result": "credential_resumed"}, "adapter→server", qos=2, correlation_id=correlation_id, ack_state="acknowledged", retry_count=3)
        elif case_id == "gateway_offline":
            self.conn.execute("UPDATE devices SET status = 'online' WHERE id IN ('203-gateway', '203-hvac')")
            self.conn.execute("UPDATE integrations SET status = 'healthy', retry_count = 0 WHERE id = 'mqtt'")
            self._set_reported("203-gateway", {"connected": True, "queue_depth": 0})
            self.mqtt.publish(
                "hotel/room/203/gateway/replay",
                {"action": "power_cycle", "result": "replayed"},
                "server→device",
                qos=2,
                correlation_id=correlation_id,
                ack_state="replayed",
                retry_count=1,
                replayed=True,
            )
            job_state = "replayed"
        elif case_id == "occupancy_mismatch":
            self._set_reported("202-mmwave", {"presence": False})
            self.conn.execute("UPDATE rooms SET status = 'ready', occupancy = 'vacant', open_issues = 0 WHERE id = 202")
        elif case_id == "water_leak":
            self._set_reported("201-leak", {"leak": False})
            self._set_reported("201-valve", {"valve": "closed"}, {"valve": "closed"})
            self.conn.execute(
                "UPDATE rooms SET status = 'cleaning', open_issues = MAX(open_issues - 1, 0) WHERE id = 201"
            )
            self.conn.execute("DELETE FROM energy_points WHERE room_id = 201 AND captured_at = '2026-08-01T20:30:00+09:00'")
            self.mqtt.publish("hotel/room/201/device/201-valve/command", {"action": "valve_close", "requester_role": "admin"}, "server→device", qos=2, correlation_id=correlation_id, ack_state="acknowledged")
        else:
            self.conn.execute("DELETE FROM energy_points WHERE room_id = 103 AND captured_at = '2026-08-01T21:00:00+09:00'")
            self.conn.execute("UPDATE rooms SET status = 'occupied', power_kw = 2.1, open_issues = 0 WHERE id = 103")

        self._finish_job(correlation_id, job_state)
        self._case_states[case_id] = "recovered"
        self._record_event(
            "case_recovery", "info", None,
            f"케이스 복구: {definition['title']}", "recovery-worker", job_state,
            {"case_id": case_id, "correlation_id": correlation_id, "transition": "active→recovered"},
        )
        return next(case for case in self.case_catalog() if case["id"] == case_id)

    @synchronized
    def integrations(self):
        return self._rows("SELECT * FROM integrations ORDER BY id")

    @synchronized
    def events(self, limit=80):
        rows = self._rows("SELECT * FROM events ORDER BY id DESC LIMIT ?", (limit,))
        for row in rows:
            row["metadata"] = json.loads(row["metadata"])
        return rows

    @synchronized
    def energy(self):
        series = self._rows("SELECT captured_at, SUM(electricity) AS electricity, SUM(gas) AS gas, SUM(water) AS water FROM energy_points GROUP BY captured_at ORDER BY captured_at")
        by_room = self._rows("SELECT room_id, ROUND(SUM(electricity), 2) AS electricity, ROUND(SUM(gas), 3) AS gas, ROUND(SUM(water), 2) AS water FROM energy_points GROUP BY room_id ORDER BY room_id")
        totals = {key: round(sum(row[key] for row in series), 2) for key in ("electricity", "gas", "water")}
        anomalies = [
            {
                "room_id": row["room_id"], "captured_at": row["captured_at"],
                "metric": "electricity", "value": row["electricity"], "marker": "electricity_spike",
            }
            for row in self._rows(
                "SELECT room_id, captured_at, electricity FROM energy_points WHERE electricity >= 3 ORDER BY captured_at"
            )
        ]
        anomalies.extend(
            {
                "room_id": row["room_id"], "captured_at": row["captured_at"],
                "metric": "water", "value": row["water"], "marker": "water_leak",
            }
            for row in self._rows(
                "SELECT room_id, captured_at, water FROM energy_points WHERE water >= 1 ORDER BY captured_at"
            )
        )
        valve = next(device for device in self.devices(201) if device["id"] == "201-valve")
        valve_state = valve["state"]["twin"]["reported"]["valve"]
        water_status = "cutoff" if valve_state == "closed" else ("leak_detected" if any(item["marker"] == "water_leak" for item in anomalies) else "normal")
        return {
            "series": series,
            "by_room": by_room,
            "totals": totals,
            "anomalies": anomalies,
            "water_status": water_status,
            "active_cases": [case for case in self.case_catalog() if case["state"] == "active"],
            "unit": {"electricity": "kWh", "gas": "㎥", "water": "㎥"},
        }

    @synchronized
    def pricing(self):
        occupancy = round(sum(room["occupancy"] == "occupied" for room in self.rooms()) / 6 * 100)
        base = 118000
        event_signal = "지역 전시회 D-2"
        multiplier = 1.18 if occupancy >= 50 else 1.05
        recommended = round(base * multiplier / 1000) * 1000
        energy_spike_active = self._case_states["energy_spike"] == "active"
        energy_signal = (
            {"label": "에너지 비용", "value": "비정상 부하 감지", "impact": "자동반영 차단"}
            if energy_spike_active
            else {"label": "에너지 비용", "value": "기준 범위", "impact": "0%"}
        )
        return {
            "recommended_price": recommended,
            "currency": "KRW",
            "occupancy_rate": occupancy,
            "confidence": 0.82,
            "status": "DESIGN DEMO",
            "signals": [
                {"label": "예약률", "value": f"{occupancy}%", "impact": "+8%"},
                {"label": "지역 이벤트", "value": event_signal, "impact": "+10%"},
                energy_signal,
            ],
            "explanation": "예약률·지역 이벤트·운영비 신호를 설명 가능한 가중치로 결합한 시연용 추천값입니다.",
        }

    @synchronized
    def ai_assistant(self, query):
        query = (query or "객실 운영 현황 요약").strip()
        incident_count = sum(event["severity"] == "critical" for event in self.events())
        active_cases = [case for case in self.case_catalog() if case["state"] == "active"]
        return {
            "query": query,
            "mode": "ON-PREMISE RAG / SIMULATED",
            "answer": f"현재 운영 데이터와 숙박 운영 지식베이스를 기준으로 ‘{query}’를 분석했습니다. 활성 경보 {incident_count}건 중 우선순위가 높은 객실부터 확인하고, 승인된 운영자 명령으로 냉난방 장치를 점검하는 것이 적절합니다.",
            "sources": [
                {"title": "객실 장애대응 절차서", "page": 12, "snippet": "온도 임계값 초과 시 장치 상태·통신·설정값을 순서대로 확인"},
                {"title": "IoT 메시징 및 감사 로그 설계서", "page": 8, "snippet": "제어 명령은 MQTT QoS 2와 요청자·상관 ID를 함께 기록"},
                {"title": "운영자 교육자료", "page": 21, "snippet": "위험 명령은 이중 확인 후 실행하고 결과를 이력에서 검토"},
            ],
            "recommended_actions": [
                {"label": "객실 203 냉난방 상태 확인", "priority": "P1", "action": "cooling_on"},
                {"label": "MQTT 장치 재접속·신호 확인", "priority": "P2", "action": "inspect_signal"},
                {"label": "처리 결과 감사 이력 확인", "priority": "P2", "action": "review_audit"},
            ],
            "confidence": 0.86,
            "tool_plan": [
                {"step": 1, "tool": "digital_twin", "decision": "reported/desired 상태 비교"},
                {"step": 2, "tool": "operation_queue", "decision": "복구 작업과 재시도 확인"},
                {"step": 3, "tool": "human_approval", "decision": "위험 명령은 승인 후 실행"},
            ],
            "active_cases": active_cases,
            "safety_decisions": [
                {"decision": "no_autonomous_high_risk_control", "status": "enforced"},
                {"decision": "privacy_preserving_occupancy", "status": "enforced"},
            ],
            "safe_boundary": "외부 API 호출 없음 · 개인정보 비식별 목업 · 최종 실행은 운영자 승인",
        }

    @synchronized
    def dashboard(self):
        rooms = self.rooms()
        devices = self.devices()
        active_alerts = [room for room in rooms if room["status"] == "attention"]
        active_cases = [case for case in self.case_catalog() if case["state"] == "active"]
        jobs = self.operation_jobs()
        open_jobs = [job for job in jobs if job["state"] not in {"completed", "replayed"}]
        energy_total = round(sum(room["energy_today"] for room in rooms), 1)
        return {
            "kpis": {
                "rooms_total": len(rooms),
                "rooms_occupied": sum(room["occupancy"] == "occupied" for room in rooms),
                "rooms_attention": len(active_alerts),
                "devices_online": sum(device["status"] == "online" for device in devices),
                "devices_total": len(devices),
                "energy_today": energy_total,
                "audit_events": self.conn.execute("SELECT COUNT(*) FROM events").fetchone()[0],
                "occupancy_rate": round(sum(room["occupancy"] == "occupied" for room in rooms) / len(rooms) * 100),
                "cases_active": len(active_cases),
                "jobs_open": len(open_jobs),
            },
            "rooms": rooms,
            "alerts": self.events(5),
            "integrations": self.integrations(),
            "scenario": dict(self._scenario),
            "mqtt": self.mqtt.recent(8),
            "active_cases": active_cases,
            "operation_jobs": jobs,
        }

    @synchronized
    def device_lab(self):
        devices = self.devices()
        protocols = sorted({device["protocol"] for device in devices})
        validation_summary = {
            "passed": sum(device["state"]["validation"]["status"] == "passed" for device in devices),
            "attention": sum(device["state"]["validation"]["status"] == "attention" for device in devices),
            "mode": "DEMONSTRATOR PROFILES",
        }
        return {
            "devices": devices,
            "protocols": protocols,
            "validation_summary": validation_summary,
            "mqtt": self.mqtt.recent(100),
            "operation_jobs": self.operation_jobs(),
            "active_cases": [case for case in self.case_catalog() if case["state"] == "active"],
        }

    @synchronized
    def run_demo_step(self, step, role="operator", confirm_token=None):
        progress_map = {"reset": 0, "reservation": 12, "door": 25, "checkin": 38, "incident": 50, "analyze": 63, "control": 75, "checkout": 100}
        if step not in progress_map:
            raise ValueError(f"지원하지 않는 데모 단계입니다: {step}")
        if role == "partner":
            raise PermissionError("파트너 역할은 조회 전용이며 상태 변경 작업을 실행할 수 없습니다.")
        if step == "door" and role != "admin":
            raise PermissionError("출입 코드 발급은 관리자 역할만 실행할 수 있습니다.")
        if step == "control" and role != "admin":
            raise PermissionError("발표 시나리오 원격 조치는 관리자 역할만 실행할 수 있습니다.")
        predecessor = {
            "reservation": "reset",
            "door": "reservation",
            "checkin": "door",
            "incident": "checkin",
            "analyze": "incident",
            "control": "analyze",
            "checkout": "control",
        }
        if step != "reset" and self._scenario["step"] != predecessor[step]:
            raise ValueError("발표 시나리오 단계를 순서대로 실행해야 합니다.")
        if step == "reset":
            data = self.reset_demo()
            message = "정상 운영 기준 데이터와 발표 시나리오가 준비되었습니다."
        elif step == "reservation":
            data = self.confirm_reservation(self.demo_reservation_id)
            message = "예약 확정과 PMS·CMS 객실 상태 동기화를 완료했습니다."
        elif step == "door":
            data = self.issue_door_code(self.demo_reservation_id)
            message = "투숙객용 임시 숫자 출입 코드 발급을 완료했습니다."
        elif step == "checkin":
            data = self.check_in(self.demo_reservation_id)
            message = "체크인에 따라 재실·도어락·객실 운영 상태가 전환되었습니다."
        elif step == "incident":
            data = self.simulate_incident(self.demo_room_id, "temperature")
            message = "MQTT 온도 이상 이벤트를 수신하고 객실 경보를 생성했습니다."
        elif step == "analyze":
            data = self.ai_assistant("객실 203 온도 이상 원인과 조치")
            self._record_event("ai_analysis", "info", self.demo_room_id, "로컬 RAG 기반 장애 원인·조치 분석 완료", "ai-assistant", "success", {"mode": data["mode"]})
            self.conn.commit()
            message = "온프레미스 RAG·Agent 시연 결과와 문서 페이지 근거를 표시했습니다."
        elif step == "control":
            if confirm_token != "CONFIRM":
                raise ValueError("발표 시나리오 원격 조치는 이중 확인이 필요합니다. 확인 토큰을 전달하세요.")
            device = next(device for device in self.devices(self.demo_room_id) if device["type"] == "hvac")
            data = self.control_device(
                self.demo_room_id,
                device["id"],
                "cooling_on",
                role=role,
                confirm_token=confirm_token,
            )
            message = "관리자 이중 확인 후 냉난방 원격 조치를 실행했습니다."
        else:
            data = self.check_out(self.demo_reservation_id)
            message = "체크아웃·도어락 만료·객실 정비 상태 전환·감사 이력 확정을 완료했습니다."
        self._scenario = {"step": step, "progress": progress_map[step], "status": "completed" if progress_map[step] == 100 else "in_progress"}
        return {"step": step, "success": True, "progress": progress_map[step], "status": self._scenario["status"], "message": message, "data": data, "dashboard": self.dashboard()}

    @synchronized
    def close(self):
        self.conn.close()
