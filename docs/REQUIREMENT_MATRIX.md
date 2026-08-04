# YOnLab House Control MVP v0.2 요구사항 매핑

이 문서는 현재 실행 코드와 API/UI 필드에 맞춘 제안 시연 범위다. 라이브 벤더 계정, 실장치 설치, 생산 배포, 운영 보안 인증, 라이브 모델 추론은 포함하지 않는다.

## 구현 수준 기준

| 수준 | 판정 기준 |
| --- | --- |
| `MVP 구현` | 로컬 Python/SQLite/인프로세스 시뮬레이터에서 요청을 실행하고 API·화면·감사 증거를 반환함. mutation은 역할 검증과 lock/savepoint 경계를 통과함 |
| `SIMULATED ADAPTER` | 외부 PMS/CMS/Tuya/도어락/브로커/센서/AI 경계를 결정적 시드·상태·메시지로 재현함 |
| `DESIGN READY` | 실 credential, 벤더 계약/SDK, TLS, 운영 IAM/SIEM, 실장치 인증, 실제 폐쇄망 모델을 연결할 설계 경계이며 현재 동작을 뜻하지 않음 |

## 고정 demonstrator profile

| 항목 | 실제 v0.2 값 | 근거 API/UI 필드 |
| --- | --- | --- |
| 객실 | 6 | `GET /api/dashboard → kpis.rooms_total`, `GET /api/rooms` |
| 장치 profile | 60 simulated profiles | `GET /api/device-lab → devices`, 화면의 `60 demonstrator profiles` |
| 장치 type | 10 | `devices[].type`: `hvac`, `light`, `door_lock`, `sensor`, `smart_meter`, `occupancy_sensor`, `leak_sensor`, `smart_valve`, `gateway`, `edge_camera` |
| protocol | 7 | `protocols`: `BLE`, `MQTT`, `Matter`, `Modbus`, `RTSP/ONVIF`, `Tuya`, `Zigbee` |
| profile metadata | 모든 profile에 시연 metadata | `state.profile.{name,version,provenance,hardware_claim}`, `firmware`, `last_seen`, `twin.{desired,reported}`, `validation`, `runtime`; `hardware_claim`은 `simulated profile; no live hardware` |

## 9개 화면 ↔ 구현/시뮬레이션/생산 경계

| 화면 (key) | `MVP 구현` 증거 | `SIMULATED ADAPTER` 경계 | `DESIGN READY`/생산 경계 |
| --- | --- | --- | --- |
| 통합 개요 (`overview`) | `/api/dashboard`의 `kpis.{rooms_total,devices_online,devices_total,cases_active,jobs_open}`, `rooms`, `alerts`, `scenario.progress`, `active_cases`, `operation_jobs`; 역할별 8단계 rail; mutation `data`와 같은 lock에서 만든 response dashboard | PMS/CMS/장치 상태를 결정적 기준 데이터로 오케스트레이션 | 운영 multi-property 집계, 실 source 상태와 SLA/runbook 연결 |
| 객실 관제 (`rooms`) | `/api/rooms`의 `status`, `occupancy`, `temperature`, `humidity`, `power_kw`, `open_issues`, `devices[].state.twin.{desired,reported}`; 역할 제한과 guarded control | 환경·도어·mmWave occupancy profile과 MQTT command ACK | 실제 센서 calibration, 장치별 firmware 회귀, 운영 IAM/RBAC, 현장 interlock |
| 예약·동기화 (`reservations`) | `/api/reservations`의 `id`, `source`, `status`, `door_code`, `door_code_valid_until`, `door_status`; `pending → confirmed → checked_in → checked_out`; `door-code`는 관리자 전용, partner action은 읽기 전용 | PMS/CMS 채널 정규화, legacy-door 발급/timeout/retry/fallback 상태 | 실 PMS/CMS API 계약, deduplication 정책, 도어락 SDK와 credential delivery. QR payload/이미지는 현재 없음 |
| 장치·MQTT (`devices`) | `/api/device-lab`의 `devices`, `protocols`, `validation_summary`, `mqtt`, `operation_jobs`, `active_cases`; 표에 장치 `status`, `state.twin.desired`, `state.twin.reported`를 직접 표시해 gateway queue/leak 값을 확인; trace `topic`, `payload`, `direction`, `qos`, `correlation_id`, `ack_state`, `retry_count`, 명시적 boolean `replayed`, `retained` | 60개 digital-twin profile과 인프로세스 MQTT delivery/retry/replay | 실제 60대 설치를 의미하지 않음; TLS broker, 장치 인증키, 실장치/firmware certification 필요 |
| 이벤트·감사 (`events`) | `/api/events`의 `created_at`, `kind`, `severity`, `room_id`, `message`, `actor`, `result`, `metadata.{correlation_id,case_id,topic}` 검색/표시; 정상 incident는 `INCIDENT-{room}-{KIND}-001`을 MQTT와 event에 동일하게 기록 | case, adapter, MQTT, control을 한 로컬 timeline으로 재현 | 운영 보존기간, 위변조 방지, IAM identity, 외부 SIEM export |
| 에너지·프라이싱 (`analytics`) | `/api/energy`의 `water_status`, `series`, `by_room`, `totals`, `anomalies`, `unit`을 화면에 표시; `/api/pricing`의 `recommended_price`, `confidence`, `status`, `signals`, `explanation` | 누수/전력 급증 point와 `DESIGN DEMO` 가격 추천을 재생 | 계량기 원천 품질, 결측/이상치 pipeline, 승인 정책. 추천은 자동 가격 명령이 아님 |
| AI 운영지원 (`ai`) | `/api/ai/context`·`POST /api/ai/query`가 `query`, `answer`, `sources[{title,page,snippet}]`, `confidence`, `tool_plan`, `active_cases`, `safety_decisions`, `safe_boundary`를 결정적으로 반환·표시 | mode `ON-PREMISE RAG / SIMULATED`; 답변/근거/page는 hard-coded 시연 데이터이며 라이브 retrieval/inference가 아님 | 실제 폐쇄망 model/RAG index, 평가·guardrail, tool authorization, human approval orchestration |
| 연동센터 (`integrations`) | `/api/integrations`의 `id`, `name`, `category`, `status`, `latency_ms`, `last_sync`, `mode`, `retry_count`; `/api/operations`의 `category`, `target`, `state`, `attempts`, `correlation_id`, `summary`, `updated_at`; proof strip은 `circuit_state metadata는 제공 시 표시`로 경계를 명시 | seeded PMS/CMS/Tuya/legacy-door/MQTT adapter status와 recovery queue | 실 credential·SDK·certification·circuit breaker. 현재 API에는 `circuit_state`가 없고 card는 `미제공 · adapter status only`로 표시 |
| 시나리오 랩 (`lab`) | `/api/demo/cases`의 `id`, `title`, `severity`, `affected_screens`, `state`, `correlation_id`; 여섯 카드와 원자적 `ready → active → recovered`; 응답 `{data,dashboard}` snapshot | 결정적 장애 주입, queue/MQTT/교차 화면 증거, reset/replay | 실제 장애주입 승인, 벤더별 runbook, 운영 alert/escalation, 실물 안전 interlock |

## RFP 요구사항 ↔ 현재 증거

| 요구사항 | 현재 v0.2에서 확인하는 기능 | 화면/API |
| --- | --- | --- |
| COMMON-01 | 공통 상태 badge, JSON REST, 통제된 한국어 오류, v0.2 health identity | 전체 / `GET /api/health` |
| AUTH-01 | 중앙 mutation role 검증; partner는 모든 영속 mutation route에서 조회 전용; door code/presenter door·control/door unlock/누수 복구는 관리자 경계; UI도 동일 button disable/alert | 상단 role / 전체 mutation 화면·API. 실제 identity 인증은 미구현 |
| DASH-01 | 객실·장치·활성 case·열린 job KPI와 scenario progress | 통합 개요 / `GET /api/dashboard` |
| ROOM-01/02 | 재실·온습도·전력·주의 상태, digital twin, type-safe control | 객실 관제 / `GET /api/rooms`, `POST .../control` |
| IOT-01 / HW-01 | 60/10/7 inventory, profile/firmware/last-seen/validation, desired/reported | 장치·MQTT / `GET /api/device-lab`. batch provisioning UI는 없음 |
| MQ-01 | device→server telemetry와 server→device command, QoS/correlation/ACK/retry/retained, gateway recovery의 `ack_state=replayed` + `replayed=true`, 정상 incident 고정 correlation | 장치·MQTT / `GET /api/mqtt`, `mqtt_simulator.py` |
| DATA-01 | 전기·가스·수도 `series`, `by_room`, `totals`, anomaly, 화면에 노출되는 `water_status` | 에너지·프라이싱 / `GET /api/energy` |
| HIST-01 | 상태·case·제어 이력의 actor/result/timestamp/correlation | 이벤트·감사 / `GET /api/events` |
| EXT-01 | 예약 상태와 seeded PMS/CMS adapter 동기화, conflict/reconciliation | 예약·동기화 / 연동센터 |
| DOOR-01 / CMSDOOR-01 | 관리자 전용 6자리 door code 발급·만료, timeout hold/retry/manual-key fallback | 예약·동기화 / 연동센터. QR 없음 |
| CMSSYNC-01 / PMSVERIFY-01 | 순서가 강제되는 8단계 예약→체크아웃 E2E; step 3 door와 step 7 control은 admin; 응답 dashboard는 mutation과 같은 lock snapshot | 통합 개요 / `POST /api/demo/step` |
| TUYA-01 | seeded Tuya adapter mode/status/latency/retry 표현 | 연동센터. 라이브 Tuya 계정/API 없음 |
| PRICING-01/02 | 예약률·지역 이벤트·에너지 비용 signal과 confidence/explanation/자동반영 차단 | 에너지·프라이싱 / `GET /api/pricing` |
| AICS-01/02 | 결정적 simulated answer/source/page/confidence와 외부 전송 없음 경계 | AI 운영지원. 실제 LLM/RAG inference 없음 |
| AGENT-01/02 | tool plan과 `no_autonomous_high_risk_control`, human approval 설계 | AI 운영지원. tool 실행 Agent는 미구현 |
| Scenario Lab | 여섯 unusual case의 상태 전이, correlated job/event/MQTT evidence, reset | 시나리오 랩 / case·operations API |

## 권한·일관성 계약

| 계약 | 구현된 동작 | 경계 |
| --- | --- | --- |
| Partner read-only | `partner`가 `/api/demo/reset`, 모든 demo step, 예약 mutation, room incident/control, case trigger/recover를 호출하면 공통 403 `파트너 역할은 조회 전용이며 상태 변경 작업을 실행할 수 없습니다.`; UI의 해당 control은 disabled/`읽기 전용` | `POST /api/ai/query`는 영속 mutation이 아니므로 허용. 실제 인증/identity provider는 미구현 |
| 관리자 전용 접근 | normal step `door`, 직접 reservation `door-code`, `door_unlock`은 관리자 필요; presenter `control`과 water recovery는 admin + exact `CONFIRM` 필요 | UI role은 시연용이며 운영 IAM이 아님 |
| Atomic mutation | `reset_demo`, case trigger/recover는 SQLite `SAVEPOINT`와 `_runtime_snapshot()`을 사용하고 실패 시 SQL, case/scenario 식별자, MQTT messages/sequence를 함께 rollback | 단일 Python process/SQLite 경계이며 분산 transaction이 아님 |
| Response snapshot | HTTP mutation은 `mutate_and_snapshot()` 아래에서 mutation result와 `dashboard()`를 같은 `RLock` 범위에서 구성 | 응답의 `data`와 `dashboard` 사이에 다른 mutation이 삽입되지 않음 |

## 시나리오 랩 6개 case

공통 API:

- `GET /api/demo/cases`
- `POST /api/demo/cases/{case_id}/trigger`
- `POST /api/demo/cases/{case_id}/recover`
- `GET /api/operations`
- `POST /api/demo/reset`

성공한 trigger/recover 응답은 `{success, data, dashboard}`이고, card 상태는 `ready`, `active`, `recovered`를 사용한다.

| Case ID / API title | 영향 화면 metadata | Trigger의 실제 증거 | Recovery의 실제 증거 |
| --- | --- | --- | --- |
| `duplicate_booking` / `Duplicate OTA booking` | `reservations`, `integrations`, `events` | 예약 2001 `conflict`, CMS `attention`, `reconciliation` job `queued` | 예약 `cancelled`, CMS `healthy`, job `completed`, correlated recovery event |
| `door_timeout` / `Door-lock timeout` | `reservations`, `integrations`, `events` | legacy-door `attention`, retry 3, timeout MQTT, `access_retry` queued, issuance held, `front_desk_manual_key` fallback | `credential_resumed` ACK, adapter healthy, job completed, 발급 재개 |
| `gateway_offline` / `Gateway offline` | `devices`, `integrations`, `events` | `203-gateway`/`203-hvac` offline, desired queue 0 / reported queue 1, retained Last Will, store-forward queued | 장치 online, reported queue 0, MQTT adapter healthy, replay `ack_state=replayed` + `replayed=true`, job `replayed` |
| `occupancy_mismatch` / `Occupancy mismatch` | `rooms`, `events`, `ai` | room 202의 mmWave presence와 vacant PMS/door 근거 불일치, room attention, human-review `blocked` | mmWave false, room `ready/vacant`, job completed, correlated audit 유지 |
| `water_leak` / `Water leak` | `rooms`, `devices`, `energy`, `events` | room 201 attention, leak reported true, 3.2㎥ point, retained leak MQTT, safety job `awaiting_admin` | admin + exact `CONFIRM` 후 leak false, valve desired/reported closed, room cleaning, point 제거, command acknowledged, `water_status=cutoff` |
| `energy_spike` / `Energy spike` | `energy`, `rooms`, `ai` | room 103 전력 8.8, anomaly MQTT, review job, pricing signal `비정상 부하 감지 / 자동반영 차단` | injected point 제거, room power 2.1/status occupied, job completed, audit 이력 유지. UI는 `energy` link를 `analytics`로 변환 |

누수 복구 권한은 API에서 별도로 검증된다.

| 요청 | 결과 |
| --- | --- |
| `{role: "operator"}` | 403, 관리자 역할 필요 |
| `{role: "admin"}` | 400, 이중 확인 필요 |
| `{role: "admin", confirm_token: "CONFIRM"}` | 200, `recovered` |

프런트엔드는 선택 역할이 운영자/협력사이면 접근 가능한 관리자 전환 오류만 표시하고 modal/POST를 만들지 않는다. 관리자는 `고위험 누수 복구` modal 확인 전에는 POST하지 않으며, 확인 시 위 admin/`CONFIRM` payload를 정확히 한 번 보낸다. 이 UI 역할과 payload는 실제 관리자 인증을 대체하지 않는다.

## 실제 운영 전 교체/추가할 경계

1. SQLite 예약·integration seed를 실제 PMS/CMS/Tuya/도어락 API adapter와 credential vault로 교체한다.
2. `MQTTSimulator`를 TLS, 장치별 인증, broker persistence/ACL을 갖춘 MQTT 환경으로 교체한다.
3. demonstrator device profile을 실제 장치 inventory, firmware matrix, certification 결과로 교체한다.
4. `ai_assistant()`의 결정적 응답을 검증된 폐쇄망 model, RAG index, 평가/guardrail, 승인된 tool runtime으로 교체한다.
5. 에너지 point를 실계량 원천, 품질·결측·이상치 pipeline과 연결한다.
6. UI role을 실제 identity provider, 서버 권한, 승인 workflow, 감사 보존·SIEM과 연결한다.
