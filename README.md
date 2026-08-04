# YOnLab House Control MVP v0.2

숙박시설의 객실·예약·장치·에너지·운영 이벤트를 통합 관제하는 AIoT 기술 시연용 로컬 demonstrator입니다. Python 표준 라이브러리 HTTP 서버, SQLite, 브라우저 SPA, 인프로세스 MQTT 시뮬레이터만 사용하며 외부 패키지나 외부 계정 없이 실행됩니다.

공개 저장소: [yubi-lee/yonlab-house-control](https://github.com/yubi-lee/yonlab-house-control)

## v0.2 변경 요약

v0.1 예약 화면에는 버튼 HTML을 만드는 함수와 API 변경 요청을 보내는 함수가 같은 이름을 사용한 결함이 있었습니다. 브라우저가 API 함수를 렌더러로 잘못 선택해 화면에 `[object Promise]`가 나타나고, 잘못된 예약 ID가 서버로 전달될 수 있었습니다. v0.2는 두 역할을 `renderReservationAction`과 `submitReservationAction`으로 분리하고, 화면 렌더링 중 POST가 발생하지 않는 회귀 테스트와 잘못된 ID를 안전한 400 응답으로 바꾸는 HTTP 검증을 포함합니다.

이번 릴리스는 다음 demonstrator 프로필을 고정합니다.

- 화면 9개: `통합 개요`, `객실 관제`, `예약·동기화`, `장치·MQTT`, `이벤트·감사`, `에너지·프라이싱`, `AI 운영지원`, `연동센터`, `시나리오 랩`
- 시뮬레이션 장치 프로필 60개, 타입 10종, 프로토콜 7종
- 타입: `hvac`, `light`, `door_lock`, `sensor`, `smart_meter`, `occupancy_sensor`, `leak_sensor`, `smart_valve`, `gateway`, `edge_camera`
- 프로토콜: `BLE`, `MQTT`, `Matter`, `Modbus`, `RTSP/ONVIF`, `Tuya`, `Zigbee`
- 재생 가능한 비정상 케이스 6개: 중복 OTA 예약, 도어락 타임아웃, 게이트웨이 오프라인, 재실 불일치, 누수, 에너지 급증
- 접근 코드 발급과 정상 rail의 3단계 `door`, 7단계 `control`은 관리자 전용이며, 협력사(`partner`)는 모든 영속 상태 변경 route에서 조회 전용
- case/reset 변경은 SQLite savepoint, runtime case/scenario 상태, MQTT messages/sequence를 함께 복원하는 원자적 경계이고, mutation의 `data`와 `dashboard`는 같은 lock 안에서 구성

60개 항목은 실제 설치 장비가 아니라 펌웨어·프로필·desired/reported twin·검증 상태를 가진 결정적 demonstrator profile입니다.

## 구현 수준 표기

모든 화면의 proof strip은 같은 세 경계를 사용합니다.

| 표기 | 이 릴리스에서 뜻하는 범위 |
| --- | --- |
| `MVP 구현` | 로컬 Python/SQLite/인프로세스 시뮬레이터에서 실제로 실행되고 API·화면·감사 증거로 확인되는 동작 |
| `SIMULATED ADAPTER` | PMS, CMS, 도어락, Tuya, MQTT 장치, 에너지 신호, RAG 출력 등 외부 경계를 결정적 시드와 어댑터 상태로 재현한 부분 |
| `DESIGN READY` | 실계정 credential, 벤더 SDK/인증, TLS 브로커, 운영 IAM·SIEM, 실장치 회귀, 실제 폐쇄망 모델 추론을 연결하기 위한 설계 경계. 현재 구현 또는 운영 배포를 뜻하지 않음 |

`AI 운영지원`의 답변·문서 페이지·confidence·tool plan은 로컬 Python이 반환하는 결정적 시연 데이터입니다. 라이브 모델 추론이나 실제 문서 검색 결과가 아닙니다.

## 실행

Python 3.11 이상과 Node.js가 있으면 별도 런타임 패키지 설치 없이 실행·검증할 수 있습니다.

Windows PowerShell:

```powershell
python run.py --port 8080
```

macOS/Linux:

```bash
python3 run.py --port 8080
```

브라우저에서 [http://127.0.0.1:8080](http://127.0.0.1:8080)을 열고, 종료할 때 `Ctrl+C`를 누릅니다. 기본 DB는 `hospitality_demo.sqlite3`이며 다른 경로는 `--db`로 지정할 수 있습니다.

## Cloudflare 공개 시연 주소

기존 `www.yonlab.ai`를 변경하지 않고, Cloudflare Tunnel로 이 MVP를 `https://demo.yonlab.ai`에 연결할 수 있습니다. Windows에서 MVP를 실행한 뒤 Cloudflare Dashboard의 Published application route를 다음처럼 설정합니다.

```text
demo.yonlab.ai → http://127.0.0.1:8080
```

반복 실행은 다음 PowerShell 스크립트를 사용할 수 있습니다.

```powershell
.\scripts\start_demo.ps1
```

Cloudflare Tunnel 생성, Windows Connector 설치, route 설정, 공개 health check, 종료 절차는 [cloudflare/README.md](cloudflare/README.md)에 정리되어 있습니다. Cloudflare token·credential은 프로젝트에 저장하지 않습니다.

## 정상 발표 흐름

`통합 개요`의 `정상 운영 8단계` rail은 순서가 고정되어 있습니다.

1. `데모 초기화`: 6개 객실, 60개 프로필, 예약·이벤트 기준 상태를 복원하고 케이스·복구 작업·MQTT trace를 비웁니다.
2. `예약 확정`: 예약 1001을 `confirmed`로 바꾸고 PMS·CMS 동기화 감사 이벤트를 남깁니다.
3. `도어락 발급`: 상단 역할을 `관리자`로 전환한 뒤 실행합니다. 6자리 `door_code`와 `door_code_valid_until`을 생성하며 QR 이미지는 생성하지 않습니다. `예약·동기화`의 직접 `door-code` 작업도 관리자만 실행할 수 있습니다.
4. `체크인`: 예약을 `checked_in`, 객실 203을 `occupied`로 바꿉니다.
5. `이상 발생`: 객실 203 온도 이상, attention 상태, device→server MQTT QoS 2 trace를 만듭니다.
6. `AI 분석`: `AI 운영지원`으로 이동해 결정적 답변, 세 개의 시연용 근거, 86% confidence, tool plan, safety decision을 보여줍니다.
7. `원격 조치`: 3단계부터 관리자 역할을 유지했는지 확인하고, 다른 역할로 바꿨다면 다시 `관리자`로 전환합니다. `원격 조치 이중 확인` 모달에서 확인해야만 `{step: "control", role: "admin", confirm_token: "CONFIRM"}` 요청이 전송되고, HVAC desired/reported 상태, 온도, MQTT command, 감사 결과가 갱신됩니다.
8. `체크아웃`: 접근 코드를 제거하고 예약을 `checked_out`, 객실을 `vacant/cleaning`, 진행률을 100%로 바꿉니다.

운영자는 일반 예약·체크인·incident·일반 장치 제어를 실행할 수 있지만 접근 코드 발급과 고위험 작업은 실행할 수 없습니다. 협력사는 presenter rail, 예약, incident, 장치 제어, case, reset을 포함한 모든 영속 mutation이 UI에서 비활성화되고 서버에서도 동일한 조회 전용 403으로 거절됩니다. `POST /api/ai/query`는 상태를 저장하지 않는 조회이므로 협력사도 사용할 수 있습니다. 관리자가 확인 모달을 취소하거나 Escape를 누르면 시나리오 진행 상태와 서버 상태가 바뀌지 않습니다.

## 짧은 비정상 케이스 흐름

정상 흐름과 섞지 말고 먼저 `데모 초기화`한 뒤 실행합니다.

1. `시나리오 랩`에서 `gateway_offline`의 `케이스 실행`을 누릅니다.
2. `장치·MQTT`에서 203 gateway/HVAC offline, retained Last Will과 queued trace를, `연동센터`에서 store-and-forward queue를 확인합니다.
3. 랩으로 돌아와 `복구 실행`을 누르고 replay ACK, 명시적 MQTT `replayed: true`, 장치 online, job `replayed`, 상관 이벤트가 남는지 확인합니다.
4. 다시 초기화한 뒤 `water_leak`을 실행합니다. 객실 201 attention, leak reported `true`, 3.2㎥ 사용량 이상, 화면의 `water_status=leak_detected`, `awaiting_admin` 작업을 확인합니다.
5. 역할을 `관리자`로 전환하고 `복구 실행`을 누르면 `고위험 누수 복구` 모달이 열립니다. 운영자·협력사에서는 접근 가능한 오류 알림만 나오며 모달/POST가 발생하지 않습니다. 관리자 확인 후에만 로컬 API가 `role=admin`, `confirm_token=CONFIRM`으로 밸브 차단을 요청합니다.
6. 복구 후 valve desired/reported `closed`, acknowledged MQTT command, room `cleaning`, job `completed`, case `recovered`를 확인하고 마지막에 다시 초기화합니다.

시연 UI의 역할 선택은 운영 IAM이 아닙니다. 실제 관리자 인증·승인 토큰 발급은 `DESIGN READY` 경계입니다.

## 여섯 가지 비정상 케이스

| ID | 실행 시 보이는 증거 | 복구 증거 |
| --- | --- | --- |
| `duplicate_booking` | 예약 2001 `conflict`, CMS `attention`, reconciliation job | 중복 예약 `cancelled`, CMS `healthy`, job `completed` |
| `door_timeout` | legacy-door timeout/retry 3, 발급 보류, manual-key fallback | credential resumed ACK, adapter `healthy`, job `completed` |
| `gateway_offline` | gateway/HVAC offline, desired queue 0 / reported queue 1, Last Will, store-and-forward queue | replay ACK와 `replayed: true`, reported queue 0, 장치 online, job `replayed` |
| `occupancy_mismatch` | PMS/도어/mmWave 불일치, room `attention`, human review `blocked` | room `ready/vacant`, job `completed`, 감사 이력 유지 |
| `water_leak` | leak twin, 3.2㎥ 이상, `awaiting_admin` valve job | 관리자 확인 후 valve `closed`, water `cutoff`, command ACK |
| `energy_spike` | 객실 103 전력 8.8, anomaly, 가격 신호 `자동반영 차단` | 기준 전력 복원, job `completed`, 감사 이력 유지 |

각 케이스는 `ready → active → recovered` 상태와 고정 correlation ID를 사용합니다. `POST /api/demo/reset` 또는 `데모 초기화`로 다시 `ready` 기준 상태에서 재생할 수 있습니다.

`trigger_case`, `recover_case`, `reset_demo`의 변경 경계는 SQLite savepoint와 runtime snapshot을 함께 사용합니다. 중간 오류가 발생하면 SQL row, `_case_states`/scenario 식별자, MQTT message 목록과 sequence가 모두 이전 상태로 돌아갑니다. HTTP mutation 응답의 `{data, dashboard}`도 `mutate_and_snapshot()`의 같은 재진입 lock 안에서 만들어지므로 다른 요청이 두 값 사이에 끼어든 혼합 snapshot을 반환하지 않습니다. 이는 단일 프로세스 demonstrator의 일관성 보장으로, 분산 운영 transaction을 뜻하지 않습니다.

## 화면별 기술 증거

| 화면 | 구현된 핵심 증거 |
| --- | --- |
| 통합 개요 | 객실/장치/케이스/job KPI, room twin, 상관 이벤트, 정상 8단계 rail, mutation과 같은 lock에서 만들어진 dashboard snapshot |
| 객실 관제 | 재실·환경·장치 상태, desired/reported twin, 역할 제한, guarded command |
| 예약·동기화 | 예약 상태 머신, 관리자 전용 door code/만료, 중복·충돌 격리, 역할별 다음 작업 버튼 |
| 장치·MQTT | 60/10/7 프로필, 장치 `status`, firmware/profile/last seen/validation, desired/reported twin, gateway `queue_depth`, leak state, topic·QoS·ACK·retry·`replayed` trace |
| 이벤트·감사 | timestamp, kind, room, actor, result, 고정 incident ID(`INCIDENT-203-TEMPERATURE-001`)를 포함한 correlation 기반 이력 |
| 에너지·프라이싱 | `water_status`, `series`, `by_room`, `totals`, anomaly와 설명 가능한 시연 추천/guardrail |
| AI 운영지원 | 결정적 시연 답변, sources/page, confidence, tool plan, safety decisions |
| 연동센터 | seeded adapter 상태·latency·retry와 operation/recovery queue. `circuit_state` metadata는 제공될 때만 표시하며 현재 API에는 없어 card에 `미제공`으로 표시 |
| 시나리오 랩 | 6개 케이스 카드, 영향 화면, correlation ID, 실행/복구 상태와 현재 queue/MQTT 증거 |

## 주요 API

- `GET /api/health`, `/api/dashboard`, `/api/rooms`, `/api/reservations`, `/api/events`
- `GET /api/integrations`, `/api/energy`, `/api/pricing`, `/api/mqtt`, `/api/ai/context`
- `GET /api/device-lab`, `/api/operations`, `/api/demo/cases`
- `POST /api/demo/step`, `/api/demo/reset`, `/api/demo/cases/{case_id}/{trigger|recover}`
- `POST /api/reservations/{id}/{confirm|door-code|check-in|check-out}`
- `POST /api/rooms/{id}/incident`, `/api/rooms/{id}/devices/{device_id}/control`, `/api/ai/query`

## 구조

- `run.py`: YOnLab House Control v0.2 실행 진입점
- `app.py`: 표준 라이브러리 HTTP 서버와 검증된 REST 라우팅
- `domain.py`: SQLite 도메인, 상태 전이, 감사, operation queue, 시나리오 케이스
- `mqtt_simulator.py`: 인프로세스 양방향 MQTT trace 시뮬레이터
- `web/`: dependency-free 관리자 SPA
- `tests/`: 도메인·API·정상 시나리오·프런트엔드 런타임 회귀 테스트
- `scripts/verify.py`: 릴리스 identity, 정적 화면, Python/Node, HTTP, 60/10/7, 6개 케이스와 reset을 묶은 단일 gate
- `docs/DEMO_SCRIPT.md`: 10~15분 발표 지문
- `docs/REQUIREMENT_MATRIX.md`: 화면/API/요구사항과 구현 경계 매핑

## 초기화·재생과 검증

화면에서는 `통합 개요 → 데모 초기화`, API에서는 다음 요청으로 동일한 기준 상태를 복원합니다.

```bash
curl -X POST -H 'Content-Type: application/json' -d '{"role":"operator"}' http://127.0.0.1:8080/api/demo/reset
```

릴리스 gate:

```bash
node --check web/app.js
node tests/test_frontend.js
python3 -m unittest discover -s tests -p 'test_*.py' -v
python3 scripts/verify.py
```

`scripts/verify.py`는 위 코드 검사와 테스트에 더해 Python 컴파일, 정적 asset HTTP 응답, YOnLab House Control v0.2 identity, 관리자 전용 door/control을 포함한 정상 8단계, 협력사 mutation 차단, 고정 incident correlation, 명시적 MQTT replay, visible desired/reported·gateway queue·leak·`water_status`, lock-scoped 응답 snapshot, 60/10/7 프로필, 여섯 trigger/recover 쌍과 최종 reset을 검증합니다. 실패 주입 rollback은 Python unit test가 담당하고 verifier는 이를 다시 구현하지 않습니다.

배포 ZIP을 새 디렉터리에서 확인하는 예:

```bash
release_dir="$(mktemp -d)"
unzip yonlab-house-control-v0.2-20260805.zip -d "$release_dir"
(cd "$release_dir" && python3 scripts/verify.py)
```

이 MVP는 로컬 제안 시연·기술 검증용입니다. 라이브 PMS/CMS/Tuya/도어락 계정, 상용 MQTT 브로커, 고객 장비, 운영 인증/TLS/비밀키, 생산 배포, 실제 모델 추론을 포함하지 않습니다.
