import json
import mimetypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from domain import HospitalityStore


ROOT = Path(__file__).resolve().parent
WEB_ROOT = ROOT / "web"
MAX_JSON_BODY_BYTES = 1024 * 1024
RESOURCE_NOT_FOUND_MESSAGE = "요청한 운영 리소스를 찾을 수 없습니다."
STATIC_NOT_FOUND_MESSAGE = "정적 파일을 찾을 수 없습니다."
INVALID_PATH_MESSAGE = "올바르지 않은 요청 경로입니다."
ROUTE_NOT_FOUND_MESSAGE = "요청 경로를 찾을 수 없습니다."
PARTNER_READ_ONLY_MESSAGE = "파트너 역할은 조회 전용이며 상태 변경 작업을 실행할 수 없습니다."
ADMIN_REQUIRED_MESSAGE = "이 작업은 관리자 역할만 실행할 수 있습니다."
MUTATION_ROLES = {"admin", "operator", "partner"}
SAFE_DOMAIN_ERRORS = {
    "예약 상태에서는 확정할 수 없습니다.": "예약 상태에서는 확정할 수 없습니다.",
    "확정 예약에만 도어락을 발급할 수 있습니다.": "확정 예약에만 도어락을 발급할 수 있습니다.",
    "도어락 타임아웃 복구 전에는 자격 증명 발급이 보류됩니다. 프런트 수동 키 fallback을 사용하세요.": "도어락 타임아웃 복구 전에는 자격 증명 발급이 보류됩니다. 프런트 수동 키 대체 절차를 사용하세요.",
    "확정된 예약만 체크인할 수 있습니다.": "확정된 예약만 체크인할 수 있습니다.",
    "체크인 전에 도어락 발급이 필요합니다.": "체크인 전에 도어락 발급이 필요합니다.",
    "체크인 상태의 예약만 체크아웃할 수 있습니다.": "체크인 상태의 예약만 체크아웃할 수 있습니다.",
    "위험 명령은 이중 확인이 필요합니다. confirmation token을 전달하세요.": "위험 명령은 이중 확인이 필요합니다. 확인 토큰을 전달하세요.",
    "장치 유형과 제어 명령이 호환되지 않습니다.": "장치 유형과 제어 명령이 호환되지 않습니다.",
    "ready 상태의 케이스만 활성화할 수 있습니다.": "준비 상태의 케이스만 활성화할 수 있습니다.",
    "active 상태의 케이스만 복구할 수 있습니다.": "활성 상태의 케이스만 복구할 수 있습니다.",
    "누수 밸브 차단은 이중 확인이 필요합니다. confirmation token을 전달하세요.": "누수 밸브 차단은 이중 확인이 필요합니다. 확인 토큰을 전달하세요.",
    "발표 시나리오 단계를 순서대로 실행해야 합니다.": "발표 시나리오 단계를 순서대로 실행해야 합니다.",
    "발표 시나리오 원격 조치는 이중 확인이 필요합니다. 확인 토큰을 전달하세요.": "발표 시나리오 원격 조치는 이중 확인이 필요합니다. 확인 토큰을 전달하세요.",
}


class HttpInputError(ValueError):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def parse_positive_int(value, label):
    if not isinstance(value, str) or not value.isdecimal():
        raise HttpInputError(f"{label}는 양의 정수여야 합니다.")
    parsed = int(value)
    if parsed <= 0:
        raise HttpInputError(f"{label}는 양의 정수여야 합니다.")
    return parsed


class ApiHandler(BaseHTTPRequestHandler):
    server_version = "YOnLab-House-Control/0.2"

    def log_message(self, format, *args):
        return

    @property
    def store(self):
        return self.server.store

    def send_json(self, payload, status=200):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def send_file(self, path):
        try:
            data = path.read_bytes()
        except OSError:
            self.send_json({"error": STATIC_NOT_FOUND_MESSAGE}, 404)
            return
        content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        if path.suffix == ".js":
            content_type = "text/javascript; charset=utf-8"
        elif path.suffix == ".css":
            content_type = "text/css; charset=utf-8"
        elif path.suffix == ".html":
            content_type = "text/html; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def read_json(self):
        raw_length = self.headers.get("Content-Length")
        if raw_length is None:
            if self.headers.get("Transfer-Encoding"):
                raise HttpInputError("요청 본문 길이를 확인할 수 없습니다.")
            return {}
        try:
            length = int(raw_length)
        except (TypeError, ValueError):
            raise HttpInputError("요청 본문 길이가 올바르지 않습니다.") from None
        if length < 0:
            raise HttpInputError("요청 본문 길이가 올바르지 않습니다.")
        if length > MAX_JSON_BODY_BYTES:
            raise HttpInputError("요청 본문은 1 MiB를 초과할 수 없습니다.", 413)
        if length == 0:
            return {}
        content_type = self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
        if content_type != "application/json" and not content_type.endswith("+json"):
            raise HttpInputError("JSON 요청 본문에는 application/json Content-Type이 필요합니다.")
        raw = self.rfile.read(length)
        if len(raw) != length:
            raise HttpInputError("요청 본문을 모두 읽을 수 없습니다.")
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise HttpInputError("요청 본문은 유효한 JSON 객체여야 합니다.") from None
        if not isinstance(payload, dict):
            raise HttpInputError("요청 본문은 JSON 객체여야 합니다.")
        return payload

    @staticmethod
    def string_field(payload, key, label, default=None):
        if key not in payload:
            return default
        value = payload[key]
        if not isinstance(value, str):
            raise HttpInputError(f"{label}은(는) 문자열이어야 합니다.")
        return value

    @staticmethod
    def enum_field(value, allowed, label):
        if value not in allowed:
            raise HttpInputError(f"지원하지 않는 {label}입니다.")
        return value

    def mutation_role(self, payload, *, admin_required=False, admin_error=None):
        role = self.string_field(payload, "role", "역할", "operator")
        self.enum_field(role, MUTATION_ROLES, "역할")
        if role == "partner":
            raise PermissionError(PARTNER_READ_ONLY_MESSAGE)
        if admin_required and role != "admin":
            raise PermissionError(admin_error or ADMIN_REQUIRED_MESSAGE)
        return role

    @staticmethod
    def route_not_found():
        raise HttpInputError(ROUTE_NOT_FOUND_MESSAGE, 404)

    @staticmethod
    def safe_domain_error(exc):
        return SAFE_DOMAIN_ERRORS.get(str(exc), "현재 운영 상태에서는 요청을 처리할 수 없습니다.")

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/api/health":
            self.send_json({"status": "ok", "service": "house-control", "version": "v0.2", "mode": "local-demo"})
            return
        try:
            if parsed.path == "/api/dashboard":
                self.send_json(self.store.dashboard())
            elif parsed.path == "/api/rooms":
                self.send_json(self.store.rooms())
            elif parsed.path == "/api/reservations":
                self.send_json(self.store.reservations())
            elif parsed.path == "/api/events":
                query = parse_qs(parsed.query, keep_blank_values=True)
                if "limit" in query:
                    if len(query["limit"]) != 1:
                        raise HttpInputError("이벤트 limit은 하나만 지정할 수 있습니다.")
                    limit = parse_positive_int(query["limit"][0], "이벤트 limit")
                else:
                    limit = 80
                self.send_json(self.store.events(min(limit, 200)))
            elif parsed.path == "/api/integrations":
                self.send_json(self.store.integrations())
            elif parsed.path == "/api/energy":
                self.send_json(self.store.energy())
            elif parsed.path == "/api/pricing":
                self.send_json(self.store.pricing())
            elif parsed.path == "/api/mqtt":
                self.send_json(self.store.mqtt.recent(100))
            elif parsed.path == "/api/ai/context":
                self.send_json(self.store.ai_assistant("현재 운영 현황 요약"))
            elif parsed.path == "/api/demo/cases":
                self.send_json(self.store.case_catalog())
            elif parsed.path == "/api/operations":
                self.send_json(self.store.operation_jobs())
            elif parsed.path == "/api/device-lab":
                self.send_json(self.store.device_lab())
            elif parsed.path == "/" or parsed.path == "":
                self.send_file(WEB_ROOT / "index.html")
            elif parsed.path.startswith("/web/"):
                asset_path = unquote(parsed.path.removeprefix("/web/"))
                if "\x00" in asset_path:
                    self.send_json({"error": INVALID_PATH_MESSAGE}, 400)
                else:
                    relative = (WEB_ROOT / asset_path).resolve()
                    if relative == WEB_ROOT or WEB_ROOT not in relative.parents:
                        self.send_json({"error": INVALID_PATH_MESSAGE}, 400)
                    else:
                        self.send_file(relative)
            else:
                self.send_json({"error": ROUTE_NOT_FOUND_MESSAGE}, 404)
        except HttpInputError as exc:
            self.send_json({"error": str(exc)}, exc.status)
        except KeyError:
            self.send_json({"error": RESOURCE_NOT_FOUND_MESSAGE}, 404)
        except ValueError as exc:
            self.send_json({"error": self.safe_domain_error(exc)}, 400)

    def do_POST(self):
        parsed = urlparse(self.path)
        try:
            payload = self.read_json()
            result = self.handle_post(parsed.path, payload)
            self.send_json(result)
        except HttpInputError as exc:
            self.send_json({"error": str(exc)}, exc.status)
        except PermissionError as exc:
            self.send_json({"error": str(exc)}, 403)
        except KeyError:
            self.send_json({"error": RESOURCE_NOT_FOUND_MESSAGE}, 404)
        except ValueError as exc:
            self.send_json({"error": self.safe_domain_error(exc)}, 400)
        except Exception:  # pragma: no cover - defensive HTTP boundary
            self.send_json({"error": "요청 처리 중 오류가 발생했습니다."}, 500)

    def handle_post(self, path, payload):
        if path == "/api/demo/reset":
            self.mutation_role(payload)
            snapshot = self.store.mutate_and_snapshot(self.store.reset_demo)
            return {"success": True, "step": "reset", **snapshot}
        if path == "/api/demo/step":
            step = self.string_field(payload, "step", "데모 단계", "")
            self.enum_field(step, {"reset", "reservation", "door", "checkin", "incident", "analyze", "control", "checkout"}, "데모 단계")
            admin_error = None
            if step == "door":
                admin_error = "출입 코드 발급은 관리자 역할만 실행할 수 있습니다."
            elif step == "control":
                admin_error = "발표 시나리오 원격 조치는 관리자 역할만 실행할 수 있습니다."
            role = self.mutation_role(
                payload,
                admin_required=step in {"door", "control"},
                admin_error=admin_error,
            )
            confirm_token = self.string_field(payload, "confirm_token", "confirmation token", None)
            return self.store.run_demo_step(step, role=role, confirm_token=confirm_token)
        if path == "/api/ai/query":
            query = self.string_field(payload, "query", "조회 문구", "")
            return self.store.ai_assistant(query)

        parts = path.split("/")
        if len(parts) >= 3 and parts[1:3] == ["api", "demo"] and len(parts) >= 4 and parts[3] == "cases":
            if len(parts) != 6:
                self.route_not_found()
            case_id, action = parts[4], parts[5]
            case_ids = {case["id"] for case in self.store.CASES}
            self.enum_field(case_id, case_ids, "케이스")
            self.enum_field(action, {"trigger", "recover"}, "케이스 작업")
            role = self.mutation_role(
                payload,
                admin_required=action == "recover" and case_id == "water_leak",
                admin_error="누수 밸브 차단은 관리자 역할만 실행할 수 있습니다.",
            )
            if action == "trigger":
                mutation = self.store.trigger_case
                mutation_args = (case_id,)
            else:
                confirm_token = self.string_field(payload, "confirm_token", "confirmation token", None)
                mutation = self.store.recover_case
                mutation_args = (case_id, role, confirm_token)
            return {"success": True, **self.store.mutate_and_snapshot(mutation, *mutation_args)}

        if len(parts) >= 3 and parts[1:3] == ["api", "reservations"]:
            if len(parts) != 5:
                self.route_not_found()
            reservation_id = parse_positive_int(parts[3], "예약 ID")
            action = parts[4] if len(parts) > 4 else ""
            actions = {
                "confirm": self.store.confirm_reservation,
                "door-code": self.store.issue_door_code,
                "check-in": self.store.check_in,
                "check-out": self.store.check_out,
            }
            if action not in actions:
                raise HttpInputError("지원하지 않는 예약 작업입니다.")
            self.mutation_role(
                payload,
                admin_required=action == "door-code",
                admin_error="출입 코드 발급은 관리자 역할만 실행할 수 있습니다.",
            )
            return {
                "success": True,
                **self.store.mutate_and_snapshot(actions[action], reservation_id),
            }

        if len(parts) >= 3 and parts[1:3] == ["api", "rooms"]:
            if len(parts) == 5 and parts[4] == "incident":
                room_id = parse_positive_int(parts[3], "객실 ID")
                kind = self.string_field(payload, "kind", "장애 유형", "temperature")
                self.enum_field(kind, {"temperature", "device_offline"}, "장애 유형")
                self.mutation_role(payload)
                return {
                    "success": True,
                    **self.store.mutate_and_snapshot(self.store.simulate_incident, room_id, kind),
                }
            if len(parts) != 7 or parts[4] != "devices" or parts[6] != "control":
                self.route_not_found()
            room_id = parse_positive_int(parts[3], "객실 ID")
            device_id = parts[5]
            action = self.string_field(payload, "action", "제어 명령", "")
            self.enum_field(action, self.store.ACTION_TYPES, "제어 명령")
            role = self.mutation_role(
                payload,
                admin_required=action == "door_unlock",
                admin_error="도어락 원격 해제는 관리자 역할만 실행할 수 있습니다.",
            )
            confirm_token = self.string_field(payload, "confirm_token", "confirmation token", None)
            return {
                "success": True,
                **self.store.mutate_and_snapshot(
                    self.store.control_device,
                    room_id,
                    device_id,
                    action,
                    role,
                    confirm_token,
                ),
            }
        self.route_not_found()


def make_server(host="127.0.0.1", port=8080, db_path="hospitality_demo.sqlite3"):
    server = ThreadingHTTPServer((host, port), ApiHandler)
    server.store = HospitalityStore(db_path)
    return server
