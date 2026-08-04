# YOnLab House Control MVP v0.2 발표 시연 지문

목표 시간은 12~15분입니다. 정상 8단계는 한 번 끝까지 실행하고, 비정상 branch는 기준 상태를 섞지 않도록 각각 `데모 초기화` 후 실행합니다.

## 0. 시작 전 확인 — 30초

```bash
python3 run.py --port 8080
```

브라우저에서 `http://127.0.0.1:8080`을 열고 `통합 개요`가 표시되는지 확인합니다. 발표 직전에 `데모 초기화`를 한 번 누릅니다.

발표자가 먼저 밝힐 경계:

> 이 v0.2는 로컬 Python·SQLite·브라우저 SPA demonstrator입니다. 라이브 PMS/CMS/Tuya/도어락 계정, 상용 MQTT 브로커, 실장치, 운영 배포, 라이브 모델 추론은 사용하지 않습니다. 화면의 `MVP 구현`, `SIMULATED ADAPTER`, `DESIGN READY` 표기로 실행 증거와 향후 연결 경계를 구분합니다.

## 1. 제품 개요와 9개 화면 — 2분

`통합 개요`에서 객실, 온라인 장치, 활성 케이스, 열린 복구 작업 KPI와 `Device → MQTT → State → Action → Evidence` 흐름을 보여줍니다.

화면을 짧게 순회하며 다음처럼 기술 차이를 설명합니다.

| 화면 | 보여줄 증거 | 설명할 경계 |
| --- | --- | --- |
| 통합 개요 | KPI, room twin, 상관 이벤트, 8단계 rail, mutation과 같은 lock의 dashboard snapshot | 로컬 상태 오케스트레이션 / 외부 경계는 결정적 시뮬레이션 |
| 객실 관제 | occupancy·온습도·전력, desired/reported, guarded command | mmWave·도어·환경 sensor fusion은 profile 기반; 운영 RBAC·현장 검증은 향후 경계 |
| 예약·동기화 | `pending → confirmed → checked_in → checked_out`, 관리자 전용 door code/expiry | PMS/CMS와 레거시 도어락은 simulated adapter |
| 장치·MQTT | 60/10/7, `status`, desired/reported, gateway queue, leak, correlation과 명시적 `replayed` | 실장치 60대가 아니라 demonstrator profile; 실장치 인증/회귀는 `DESIGN READY` |
| 이벤트·감사 | actor, result, timestamp, 고정 incident/case correlation ID | 로컬 감사 이력 구현; 운영 보존정책·SIEM은 미연결 |
| 에너지·프라이싱 | `water_status`, 시간/객실 roll-up, 전기·가스·수도, anomaly, 추천 근거 | 가격은 시연 추천이며 자동 가격 명령으로 보내지 않음 |
| AI 운영지원 | 시연 답변, source/page, 86% confidence, tool plan, safety decisions | 결과는 결정적 Python 응답; 라이브 RAG 검색/모델 inference가 아님 |
| 연동센터 | adapter status·latency·retry, operation/recovery queue | `circuit_state` metadata는 제공될 때만 표시; live credential 없음, 현재 API에서는 `미제공` |
| 시나리오 랩 | 6개 카드, ready/active/recovered, correlation/queue/MQTT 증거 | 실제 장애 주입이 아니라 결정적 trigger/recover runbook |

## 2. 정상 8단계 흐름 — 6~7분

각 단계는 `통합 개요 → 정상 운영 8단계`에서 순서대로 누릅니다. 다른 화면을 확인한 뒤 다음 단계 전에 `통합 개요`로 돌아옵니다.

역할 설명: `운영자`는 일반 mutation을 실행할 수 있지만 접근 코드와 고위험 작업은 실행할 수 없습니다. `협력사`는 모든 영속 mutation button이 `읽기 전용`으로 비활성화되고 직접 API 요청도 공통 403으로 거절됩니다. 상태를 저장하지 않는 AI query는 협력사도 사용할 수 있습니다.

### 1) 데모 초기화

말할 내용: “기준 상태를 한 번에 복원해 같은 발표를 반복할 수 있습니다.”

보일 증거: 진행률 0%, 객실 6개, 장치 60개, 활성 케이스 0, 열린 복구 작업 0. `시나리오 랩`의 여섯 카드가 `ready`이고 queue/MQTT trace가 비어 있습니다.

### 2) 예약 확정

`예약 확정`을 누르고 `예약·동기화`로 이동합니다.

말할 내용: “로컬 예약 상태 머신이 1001번 예약을 `pending`에서 `confirmed`로 전환하고 동기화 감사 이벤트를 남깁니다.”

보일 증거: 예약 행의 상태 `확정`, 다음 조치 `도어락 발급`. 화면 렌더링은 POST를 일으키지 않으며 실제 클릭만 mutator를 호출합니다.

### 3) 도어락 발급

먼저 상단 역할을 `관리자`로 전환합니다. `통합 개요`에서 `도어락 발급`을 누르고 다시 `예약·동기화`를 봅니다. 이후 7단계까지 관리자 역할을 유지합니다.

말할 내용: “접근 자격 발급은 정상 rail과 예약 화면의 직접 `door-code` 작업 모두 관리자만 실행할 수 있습니다. 시뮬레이션 도어락 adapter가 6자리 code와 만료 시각을 상태에 기록합니다.”

보일 증거: 코드 chip과 `door_code_valid_until`, 다음 조치 `체크인`. QR 이미지는 이 MVP에 없습니다.

### 4) 체크인

`체크인`을 누르고 `객실 관제`의 객실 203을 선택합니다.

말할 내용: “예약과 객실 재실 상태가 같은 운영 흐름에서 전환됩니다.”

보일 증거: 예약 `checked_in`, 객실 203 `occupied`, 장치 desired/reported twin과 privacy-preserving occupancy profile.

### 5) 이상 발생

`이상 발생`을 누른 뒤 `객실 관제`, `장치·MQTT`, `이벤트·감사`를 차례로 봅니다.

말할 내용: “로컬 MQTT 시뮬레이터가 객실 203 온도 이상 telemetry를 device→server 방향으로 기록하고 트윈과 감사를 갱신합니다.”

보일 증거: 객실 203 attention, 29.7°C, open incident, MQTT topic/payload/QoS 2, 그리고 MQTT와 event metadata에 동일한 고정 ID `INCIDENT-203-TEMPERATURE-001`이 표시됩니다.

### 6) AI 분석

`AI 분석`을 누르면 `AI 운영지원`으로 자동 이동합니다.

말할 내용: “운영 데이터를 입력으로 받는 인터페이스와 근거·신뢰도·도구 계획·안전 결정을 시연합니다. 이 답변과 세 개의 source/page는 고정된 시연 데이터이며 라이브 추론 결과가 아닙니다.”

보일 증거: mode `ON-PREMISE RAG / SIMULATED`, confidence 86%, 세 source/page, `digital_twin → operation_queue → human_approval` tool plan, `no_autonomous_high_risk_control` safety decision.

### 7) 원격 조치

`통합 개요`로 돌아가 3단계부터 `관리자` 역할이 유지되었는지 확인합니다. 다른 역할로 바꿨다면 다시 관리자로 전환한 뒤 `원격 조치`를 누르고, `원격 조치 이중 확인` 모달에서 `확인 후 실행`을 선택합니다.

말할 내용: “운영자·협력사는 이 단계를 실행할 수 없고, 관리자도 명시적으로 확인해야 합니다. 모달을 취소하거나 Escape를 누르면 POST와 진행 상태 변경이 없습니다.”

보일 증거: 확인 전 진행률 63%/step `analyze` 유지, 확인 후 75%/step `control`, 객실 203 정상 온도/상태, HVAC desired/reported `on/cool/22`, server→device QoS 2 command, incident resolved 감사 결과. 실제 요청은 `{step: "control", role: "admin", confirm_token: "CONFIRM"}`입니다.

### 8) 체크아웃

`체크아웃`을 누르고 예약·객실·이벤트 화면을 확인합니다.

말할 내용: “접근 자격 만료와 객실 정비 전환까지 운영 흐름을 닫습니다.”

보일 증거: 진행률 100%/completed, 예약 `checked_out`, door code 제거, 객실 203 `vacant/cleaning`, 체크아웃 감사 이벤트.

## 3. 비정상 branch A — Gateway offline — 2분

1. `데모 초기화` 후 `시나리오 랩`에서 `gateway_offline → 케이스 실행`을 누릅니다.
2. 카드의 상태 `active`, correlation `CASE-GATEWAY-OFFLINE-001`, queue `queued`, MQTT `queued`를 읽습니다.
3. `장치·MQTT` 표에서 `203-gateway`와 `203-hvac`의 `status=offline`, gateway desired `queue_depth: 0` / reported `queue_depth: 1`, retained Last Will을 확인합니다.
4. `연동센터`에서 MQTT adapter `attention`과 store-forward job을, `이벤트·감사`에서 같은 correlation ID를 확인합니다.
5. 랩으로 돌아와 `복구 실행`을 누릅니다.

복구 proof: case `recovered`, gateway/HVAC online, adapter `healthy`, reported queue depth 0, replay MQTT `ack_state=replayed`와 별도 boolean `replayed: true`, job `replayed`, trigger/recovery 이벤트의 correlation ID 일치.

말할 내용: “오프라인 중 명령을 버리지 않고 queue에 둔 뒤, 재연결 후 replay 증거까지 남기는 복구 계약입니다.”

## 4. 비정상 branch B — 고위험 Water leak — 2~3분

1. 다시 `데모 초기화`하고 `시나리오 랩`에서 `water_leak → 케이스 실행`을 누릅니다.
2. `객실 관제`에서 객실 201 attention, `장치·MQTT` 표에서 leak `status`와 desired/reported 중 reported `true`, retained MQTT evidence를 확인합니다. case의 영향 화면에는 `energy`도 포함되고, `에너지·프라이싱`에는 3.2㎥ water anomaly와 `water_status=leak_detected`가 표시됩니다.
3. 랩 카드에서 job `awaiting_admin`과 correlation `CASE-WATER-LEAK-001`을 확인합니다.
4. 역할을 `운영자` 또는 `협력사`로 둔 채 `복구 실행`을 눌러, 접근 가능한 `관리자 권한이 필요합니다.` 알림만 나오고 모달/POST가 없는 것을 보여줍니다.
5. 역할을 `관리자`로 바꾸고 다시 `복구 실행`을 누릅니다. `고위험 누수 복구` dialog가 열린 동안에는 POST가 전송되지 않습니다.
6. `관리자로 복구`를 눌러 명시적으로 확인합니다. 시연 UI는 이때 로컬 API에 `{role: "admin", confirm_token: "CONFIRM"}`을 정확히 한 번 보냅니다. API는 operator 요청을 403, admin이지만 token이 없는 요청을 400으로 거절합니다.

복구 proof: case `recovered`, valve desired/reported `closed`, room 201 `cleaning`, 화면의 `water_status=cutoff`, valve command `acknowledged`, job `completed`, recovery event. 마지막에 `데모 초기화`를 눌러 여섯 case가 모두 `ready`로 돌아오는 것을 보여줍니다.

말할 내용: “이 확인은 로컬 시연 경계입니다. 실제 관리자 인증, 승인 토큰 발급, 실물 밸브 interlock은 운영 구현 대상입니다.”

## 5. 선택 branch — Energy spike — 1분

시간이 남으면 초기화 후 `energy_spike`를 실행합니다. 객실 103 전력 8.8, `electricity_spike`, room attention과 pricing 신호 `비정상 부하 감지 / 자동반영 차단`을 보여줍니다. 복구 후 기준 전력과 job `completed`를 확인하되 anomaly 처리 이력은 `이벤트·감사`에 남는다고 설명합니다.

## 6. 마무리 — 30초

> 정상 운영에서는 예약·접근·객실·장치·감사를 하나의 상태 흐름으로 연결하고, 비정상 운영에서는 correlation ID, queue, MQTT ACK, 복구 상태로 증거를 남깁니다. 이 릴리스가 증명하는 것은 로컬 실행 계약이며, 실계정·실장치·운영 보안·실제 모델 추론은 `DESIGN READY` 경계에서 별도 검증합니다.

기술 질의가 나오면 다음을 덧붙입니다: “case/reset mutation은 SQL savepoint와 runtime/MQTT snapshot을 함께 사용해 중간 실패 시 모두 rollback됩니다. 성공 응답의 `data`와 `dashboard`는 같은 lock에서 만들어져 서로 다른 시점의 상태가 섞이지 않습니다. 이는 단일 프로세스 demonstrator의 원자성 보장입니다.”
