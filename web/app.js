const state = {
  active: "overview",
  role: "operator",
  data: { dashboard: null, rooms: [], reservations: [], events: [], integrations: [], energy: null, pricing: null, ai: null, cases: [], operations: [], deviceLab: null },
  selectedRoom: 203,
  filters: { reservation: "", device: "", event: "" },
  incidentKinds: {},
  busy: {},
  pendingConfirm: null,
  modalContent: null,
  modalBusy: false,
  modalReturnFocus: null,
  modalReturnFocusIntent: null,
  mutationCount: 0,
  epoch: 0,
  refreshPromise: null,
  aiDraft: null,
};

const pageTitles = {
  overview: "통합 개요", rooms: "객실 관제", reservations: "예약·동기화", devices: "장치·MQTT",
  events: "이벤트·감사", analytics: "에너지·프라이싱", ai: "AI 운영지원", integrations: "연동센터", lab: "시나리오 랩",
};
const scenarioSteps = [
  ["reset", "데모 초기화", "정상 운영 데이터 준비"], ["reservation", "예약 확정", "PMS·CMS 동기화"], ["door", "도어락 발급", "접근 자격 수명주기"], ["checkin", "체크인", "재실 상태 전환"],
  ["incident", "이상 발생", "MQTT 경보 수신"], ["analyze", "AI 분석", "RAG 근거·조치"], ["control", "원격 조치", "이중 확인 실행"], ["checkout", "체크아웃", "권한 만료·정비"],
];
const caseEvidence = {
  duplicate_booking: "충돌 예약 격리 · CMS reconciliation queue",
  door_timeout: "발급 보류 · retry/fallback · adapter attention",
  gateway_offline: "Last Will · store-and-forward · replay ACK",
  occupancy_mismatch: "PMS/도어/mmWave 불일치 · 자동화 차단",
  water_leak: "누수·사용량 근거 · 관리자 밸브 승인",
  energy_spike: "비정상 부하 · 가격 자동반영 차단",
};

const escapeHtml = (value) => String(value ?? "").replace(/[&<>'"]/g, (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", "'": "&#39;", '"': "&quot;" }[char]));
const array = (value) => Array.isArray(value) ? value : [];
const number = (value, fallback = 0, min = -1000000, max = 1000000) => { const parsed = Number(value); return Number.isFinite(parsed) ? Math.min(max, Math.max(min, parsed)) : fallback; };
const fixed = (value, digits = 1) => number(value).toFixed(digits);
const won = (value) => `${number(value, 0, 0).toLocaleString("ko-KR")}원`;
const time = (value) => value && !Number.isNaN(new Date(value).getTime()) ? new Date(value).toLocaleTimeString("ko-KR", { hour: "2-digit", minute: "2-digit" }) : "-";
const dateTime = (value) => value && !Number.isNaN(new Date(value).getTime()) ? new Date(value).toLocaleString("ko-KR", { month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" }) : "-";
const statusText = { occupied: "재실", ready: "준비", cleaning: "정비 중", attention: "주의", online: "온라인", offline: "오프라인", healthy: "정상", active: "활성", recovered: "복구됨", critical: "중요", info: "정보", conflict: "충돌" };
const statusClass = (value) => ["occupied", "ready", "cleaning", "attention", "online", "offline", "healthy", "active", "recovered", "critical", "conflict"].includes(value) ? value : "ready";
const pill = (value, label = statusText[value] || value || "-") => `<span class="status-pill ${statusClass(value)}">${escapeHtml(label)}</span>`;
const includesQuery = (values, query) => !query || values.some((value) => String(value ?? "").toLocaleLowerCase("ko-KR").includes(query));
const busyAttr = (key) => state.busy[key] ? ' disabled aria-busy="true"' : "";
const mutationControlAttr = (key) => state.role === "partner" ? ' disabled aria-disabled="true" title="협력사 읽기 전용"' : busyAttr(key);

async function api(path, options = {}) {
  const response = await fetch(path, { headers: { "Content-Type": "application/json" }, ...options });
  const body = await response.json();
  if (!response.ok) throw new Error(body.error || "요청을 처리하지 못했습니다.");
  return body;
}
const post = (path, payload = {}) => api(path, { method: "POST", body: JSON.stringify(payload) });
const mutationPost = (path, payload = {}) => post(path, { ...payload, role: state.role });

async function refreshAll({ mutation = false } = {}) {
  if (state.mutationCount && !mutation) return null;
  if (state.refreshPromise) {
    if (!mutation) return state.refreshPromise;
    try { await state.refreshPromise; } catch (_) { /* mutation refresh retries below */ }
  }
  const epoch = state.epoch;
  const request = Promise.all([
    api("/api/dashboard"), api("/api/rooms"), api("/api/reservations"), api("/api/events?limit=80"), api("/api/integrations"),
    api("/api/energy"), api("/api/pricing"), api("/api/demo/cases"), api("/api/operations"), api("/api/device-lab"), api("/api/ai/context"),
  ]).then(([dashboard, rooms, reservations, events, integrations, energy, pricing, cases, operations, deviceLab, ai]) => {
    if (mutation || epoch === state.epoch) state.data = { dashboard, rooms: array(rooms), reservations: array(reservations), events: array(events), integrations: array(integrations), energy, pricing, cases: array(cases), operations: array(operations), deviceLab, ai };
    render();
    return state.data;
  });
  state.refreshPromise = request;
  try { return await request; } finally { if (state.refreshPromise === request) state.refreshPromise = null; }
}

async function withMutation(key, operation) {
  if (state.busy[key]) return false;
  state.busy[key] = true;
  state.mutationCount += 1;
  state.epoch += 1;
  render();
  try { return await operation(); }
  finally { state.mutationCount -= 1; state.busy[key] = false; render(); }
}

function showToast(title, detail = "", error = false) {
  const root = document.getElementById("toast-root");
  const node = document.createElement("div");
  node.className = `toast${error ? " error" : ""}`;
  if (error) node.setAttribute?.("role", "alert");
  node.innerHTML = `<strong>${escapeHtml(title)}</strong>${detail ? `<small>${escapeHtml(detail)}</small>` : ""}`;
  root.appendChild(node);
  setTimeout(() => node.remove(), 3600);
}

function renderModal() {
  const root = document.getElementById("modal-root");
  const content = state.modalContent;
  if (!content) { root.innerHTML = ""; setModalBackground(false); return; }
  setModalBackground(true);
  root.innerHTML = `<div class="modal-backdrop"><div class="modal" role="dialog" aria-modal="true" aria-labelledby="modal-title" aria-describedby="modal-message"><h3 id="modal-title">${escapeHtml(content.title)}</h3><p id="modal-message">${escapeHtml(content.message)}</p>${content.warning ? `<div class="warning">${escapeHtml(content.warning)}</div>` : ""}<div class="modal-actions"><button class="btn" data-modal-cancel${state.modalBusy ? " disabled" : ""}>취소</button><button class="btn primary" data-modal-confirm${state.modalBusy ? ' disabled aria-busy="true"' : ""}>${state.modalBusy ? "처리 중" : escapeHtml(content.confirmLabel)}</button></div></div></div>`;
}
function setModalBackground(open) {
  const shell = document.getElementById("app-shell");
  if (!shell) return;
  shell.inert = open;
  if (open) shell.setAttribute?.("aria-hidden", "true"); else shell.removeAttribute?.("aria-hidden");
}
function showModal(title, message, warning, confirmLabel, onConfirm, returnFocusIntent = null) {
  state.modalReturnFocus = document.activeElement;
  state.modalReturnFocusIntent = returnFocusIntent;
  state.pendingConfirm = onConfirm;
  state.modalContent = { title, message, warning, confirmLabel };
  state.modalBusy = false;
  const root = document.getElementById("modal-root");
  renderModal();
  setTimeout(() => root.querySelector("[data-modal-cancel]")?.focus(), 0);
}
function restoreModalFocus(target) {
  const intent = target?.intent;
  const replacement = intent ? Array.from(document.querySelectorAll("[data-step], [data-case-focus], [data-control]")).find((node) => Object.entries(intent).every(([key, value]) => String(node.dataset?.[key] ?? "") === String(value))) : null;
  (replacement || target?.element)?.focus?.();
}
function closeModal({ restoreFocus = true } = {}) {
  const target = { element: state.modalReturnFocus, intent: state.modalReturnFocusIntent };
  state.pendingConfirm = null;
  state.modalContent = null;
  state.modalBusy = false;
  document.getElementById("modal-root").innerHTML = "";
  setModalBackground(false);
  state.modalReturnFocus = null;
  state.modalReturnFocusIntent = null;
  if (restoreFocus) restoreModalFocus(target);
  return target;
}
async function confirmModal() {
  if (!state.pendingConfirm || state.modalBusy) return false;
  const action = state.pendingConfirm;
  state.modalBusy = true;
  renderModal();
  try { return await action(); }
  finally { if (state.pendingConfirm) { state.modalBusy = false; renderModal(); } }
}

function capabilityStrip(items) {
  return `<section class="proof-strip" aria-label="기술 구현 수준">${items.map(([level, title, detail]) => `<article class="proof-item"><span class="proof-level">${escapeHtml(level)}</span><div><strong>${escapeHtml(title)}</strong><small>${escapeHtml(detail)}</small></div></article>`).join("")}</section>`;
}
function screenIntro(title, description, action, proofs) {
  return `<div class="page-intro"><div><span class="page-kicker">YONLAB HOUSE CONTROL · ENGINEERING DEMO</span><h1>${escapeHtml(title)}</h1><p>${escapeHtml(description)}</p></div>${action || ""}</div>${capabilityStrip(proofs)}`;
}

const focusDatasetKeys = ["focusIntent", "nav", "step", "room", "resAction", "resId", "incident", "incidentKind", "control", "roomId", "deviceId", "filter", "case", "caseOperation", "caseFocus"];
function focusIntentFor(node) {
  if (!node) return null;
  if (node.dataset?.focusIntent) return `focus:${node.dataset.focusIntent}`;
  const entries = focusDatasetKeys.filter((key) => key !== "focusIntent" && node.dataset?.[key] !== undefined).map((key) => [key, String(node.dataset[key])]);
  if (entries.length) return JSON.stringify(entries);
  return node.name ? `name:${node.name}` : null;
}
function captureViewFocusIntent() {
  const view = document.getElementById("view");
  const active = document.activeElement;
  return view?.contains?.(active) ? focusIntentFor(active) : null;
}
function restoreViewFocusIntent(intent) {
  if (!intent || state.modalContent) return;
  const view = document.getElementById("view");
  const replacement = Array.from(view?.querySelectorAll?.("button, input, select, textarea, [tabindex]") || []).find((node) => !node.disabled && focusIntentFor(node) === intent);
  replacement?.focus?.();
}

function render() {
  const focusIntent = captureViewFocusIntent();
  document.querySelectorAll("[data-nav]").forEach((node) => {
    const selected = node.dataset.nav === state.active;
    node.classList.toggle("active", selected);
    if (selected) node.setAttribute?.("aria-current", "page"); else node.removeAttribute?.("aria-current");
  });
  document.getElementById("page-title").textContent = pageTitles[state.active] || "운영 화면";
  const renderers = { overview: renderOverview, rooms: renderRooms, reservations: renderReservations, devices: renderDevices, events: renderEvents, analytics: renderAnalytics, ai: renderAI, integrations: renderIntegrations, lab: renderScenarioLab };
  document.getElementById("view").innerHTML = (renderers[state.active] || renderOverview)();
  restoreViewFocusIntent(focusIntent);
}

function roomDeviceCount(room) { return array(room.devices).length || array(state.data.rooms).find((item) => item.id === room.id)?.devices?.length || 0; }
function roomCard(room) {
  return `<button class="room-card ${room.status === "attention" ? "attention" : ""}" data-room="${escapeHtml(room.id)}"><div class="room-top"><span class="room-name">${escapeHtml(room.name)}</span>${pill(room.status)}</div><div class="room-type">${escapeHtml(room.room_type)} · ${roomDeviceCount(room)}개 장치</div><div class="room-metrics"><span><i class="metric-label">온도</i><b class="metric-value">${fixed(room.temperature)}°</b></span><span><i class="metric-label">습도</i><b class="metric-value">${fixed(room.humidity, 0)}%</b></span><span><i class="metric-label">전력</i><b class="metric-value">${fixed(room.power_kw)} kW</b></span></div></button>`;
}
function eventCard(event) {
  const correlation = event.metadata?.correlation_id || event.metadata?.topic || "CORRELATION PENDING";
  return `<div class="event-row"><span class="event-dot ${statusClass(event.severity)}"></span><div><div class="event-title">${escapeHtml(event.message)}</div><div class="event-sub">${escapeHtml(event.actor)} · ${escapeHtml(event.result)} · ${escapeHtml(correlation)}</div></div><time class="event-time">${dateTime(event.created_at)}</time></div>`;
}
function scenarioPanel() {
  const scenario = state.data.dashboard?.scenario || { progress: 0, step: "reset" };
  const progress = number(scenario.progress, 0, 0, 100);
  return `<div class="card scenario-card"><div class="card-header"><div><h3>정상 운영 8단계</h3><small>순서가 보장되는 presenter rail</small></div><span class="tag">${progress}%</span></div><div class="scenario-progress"><span style="width:${progress}%"></span></div><div class="scenario-list">${scenarioSteps.map(([key, label, desc], index) => { const busyKey = `step:${key}`; return `<div class="scenario-step ${scenario.step === key ? "current" : ""}"><span class="step-number">${index + 1}</span><div><strong>${escapeHtml(label)}</strong><small>${escapeHtml(desc)}</small></div><button data-step="${key}"${mutationControlAttr(busyKey)}>${state.busy[busyKey] ? "처리 중" : state.role === "partner" ? "읽기 전용" : "실행"}</button></div>`; }).join("")}</div></div>`;
}

function renderOverview() {
  const dashboard = state.data.dashboard;
  const k = dashboard?.kpis || {};
  if (!dashboard) return `<div class="loading">운영 데이터를 불러오는 중입니다…</div>`;
  const proofs = [["MVP 구현", "운영 오케스트레이션", "Device → MQTT → State → Action → Evidence"], ["SIMULATED ADAPTER", "디지털 트윈", "PMS·CMS·장치 경계의 결정적 시뮬레이션"], ["DESIGN READY", "운영 확장", "활성 케이스·복구 작업 계약"]];
  return `${screenIntro("운영 오케스트레이션", "시설 상태와 기술 증거를 한 화면에서 연결합니다.", `<button class="btn primary" data-nav="lab">이상 케이스 열기</button>`, proofs)}
    <div class="kpi-grid"><div class="card kpi"><span class="kpi-label">객실</span><div class="kpi-value">${number(k.rooms_total, array(dashboard.rooms).length, 0)}</div><div class="kpi-meta">${number(k.rooms_attention, 0, 0)}실 주의</div></div><div class="card kpi"><span class="kpi-label">장치 온라인</span><div class="kpi-value">${number(k.devices_online, 0, 0)}/${number(k.devices_total, 0, 0)}</div><div class="kpi-meta">실제 로드 데이터</div></div><div class="card kpi"><span class="kpi-label">활성 케이스</span><div class="kpi-value">${number(k.cases_active, array(dashboard.active_cases).length, 0)}</div><div class="kpi-meta warn">교차 화면 증거</div></div><div class="card kpi"><span class="kpi-label">복구 작업</span><div class="kpi-value">${number(k.jobs_open, array(dashboard.operation_jobs).length, 0)}</div><div class="kpi-meta">queue/replay 상태</div></div></div>
    <div class="orchestration card"><span>DEVICE</span><b>→</b><span>MQTT</span><b>→</b><span>STATE</span><b>→</b><span>ACTION</span><b>→</b><span>EVIDENCE</span></div>
    <div class="section-heading"><h2>객실 운영 트윈</h2><small>desired/reported 기반 상태</small></div><div class="card"><div class="room-grid">${array(dashboard.rooms).map(roomCard).join("")}</div></div>
    <div class="two-col overview-lower"><div><div class="section-heading"><h2>상관 이벤트</h2><button class="btn small" data-nav="events">감사 추적</button></div><div class="card"><div class="event-list">${array(dashboard.alerts).length ? array(dashboard.alerts).map(eventCard).join("") : `<div class="empty">현재 경보가 없습니다.</div>`}</div></div></div>${scenarioPanel()}</div>`;
}

function renderRoomDetail(room) {
  if (!room) return `<div class="card empty">객실을 선택하세요.</div>`;
  const occupancyDevice = array(room.devices).find((device) => String(device.type).includes("occupancy"));
  return `<div class="card room-detail"><div class="room-detail-head"><div><h2>${escapeHtml(room.name)}</h2><p>sensor fusion · PMS/도어/mmWave · 카메라 없는 재실 추론</p></div>${pill(room.status)}</div><div class="detail-metrics"><div class="detail-metric"><label>재실</label><strong>${room.occupancy === "occupied" ? "재실" : "공실"}</strong></div><div class="detail-metric"><label>온도</label><strong>${fixed(room.temperature)}°C</strong></div><div class="detail-metric"><label>습도</label><strong>${fixed(room.humidity, 0)}%</strong></div><div class="detail-metric"><label>mmWave</label><strong>${occupancyDevice ? "비식별" : "미구성"}</strong></div></div><div class="device-list">${array(room.devices).map((device) => { const twin = device.state?.twin || {}; const controlKey = `control:${room.id}:${device.id}`; const controlState = mutationControlAttr(controlKey); return `<div class="device-row"><div><strong>${escapeHtml(device.name)}</strong><small>${escapeHtml(device.protocol)} · ${escapeHtml(device.state?.profile?.provenance || "DEMONSTRATOR")}</small><div class="twin-line"><code>desired ${escapeHtml(JSON.stringify(twin.desired || {}))}</code><code>reported ${escapeHtml(JSON.stringify(twin.reported || {}))}</code></div></div><div class="device-actions">${pill(device.status)}${device.type === "hvac" ? `<button class="btn small" data-control="cooling_on" data-room-id="${escapeHtml(room.id)}" data-device-id="${escapeHtml(device.id)}"${controlState}>${state.role === "partner" ? "읽기 전용" : "냉방 켜기"}</button>` : ""}${device.type === "light" ? `<button class="btn small" data-control="light_off" data-room-id="${escapeHtml(room.id)}" data-device-id="${escapeHtml(device.id)}"${controlState}>${state.role === "partner" ? "읽기 전용" : "조명 끄기"}</button>` : ""}</div></div>`; }).join("")}</div><div class="incident-controls"><label>장애 유형 <select data-incident-kind="${escapeHtml(room.id)}"><option value="temperature"${state.incidentKinds[room.id] !== "device_offline" ? " selected" : ""}>온도 이상</option><option value="device_offline"${state.incidentKinds[room.id] === "device_offline" ? " selected" : ""}>장치 오프라인</option></select></label><button class="btn danger" data-incident="${escapeHtml(room.id)}"${mutationControlAttr(`incident:${room.id}`)}>${state.role === "partner" ? "읽기 전용" : "이상 이벤트 시연"}</button></div></div>`;
}
function renderRooms() {
  const room = array(state.data.rooms).find((item) => item.id === state.selectedRoom) || state.data.rooms[0];
  const proofs = [["MVP 구현", "객실 디지털 트윈", "desired/reported 상태와 guarded command"], ["SIMULATED ADAPTER", "센서 융합", "환경·도어·privacy-preserving mmWave"], ["DESIGN READY", "현장 검증", "펌웨어별 장치 회귀·RBAC 경계"]];
  return `${screenIntro("객실 디지털 트윈", "재실·환경·장치 상태를 안전한 제어 경계와 함께 봅니다.", `<span class="tag">현재 역할 ${escapeHtml(state.role)}</span>`, proofs)}<div class="two-col"><div class="card"><div class="card-header"><div><h3>객실 현황</h3><small>카드 선택으로 트윈 증거 확인</small></div><span class="tag">${array(state.data.rooms).length} rooms</span></div><div class="room-grid">${array(state.data.rooms).map(roomCard).join("")}</div></div>${renderRoomDetail(room)}</div>`;
}

function renderReservationAction(reservation) {
  const id = escapeHtml(reservation.id);
  const key = `reservation:${id}`;
  const disabled = mutationControlAttr(key);
  const readOnly = state.role === "partner";
  if (reservation.status === "pending") return `<button class="btn small primary" data-res-action="confirm" data-res-id="${id}"${disabled}>${readOnly ? "읽기 전용" : "예약 확정"}</button>`;
  if (reservation.status === "confirmed" && !reservation.door_code) return `<button class="btn small primary" data-res-action="door-code" data-res-id="${id}"${disabled}>${readOnly ? "읽기 전용" : "도어락 발급"}</button>`;
  if (reservation.status === "confirmed") return `<button class="btn small primary" data-res-action="check-in" data-res-id="${id}"${disabled}>${readOnly ? "읽기 전용" : "체크인"}</button>`;
  if (reservation.status === "checked_in") return `<button class="btn small danger" data-res-action="check-out" data-res-id="${id}"${disabled}>${readOnly ? "읽기 전용" : "체크아웃"}</button>`;
  return `<span class="muted">처리 완료</span>`;
}
function renderReservations() {
  const query = state.filters.reservation.trim().toLocaleLowerCase("ko-KR");
  const rows = array(state.data.reservations).filter((item) => includesQuery([item.guest, item.room_name, item.source, item.status, item.id], query));
  const proofs = [["MVP 구현", "예약 정합성", "pending → confirmed → checked_in → checked_out"], ["SIMULATED ADAPTER", "PMS/CMS 정규화", "중복·충돌 격리와 reconciliation queue"], ["DESIGN READY", "접근 자격 수명주기", "발급·보류·만료·감사 계약"]];
  return `${screenIntro("예약 정합성", "채널 예약을 정확한 상태 머신과 접근 자격 수명주기로 운영합니다.", `<span class="tag">${rows.length}/${array(state.data.reservations).length} 표시</span>`, proofs)}<div class="state-rail"><span>pending</span><b>→</b><span>confirmed</span><b>→</b><span>checked_in</span><b>→</b><span>checked_out</span></div><div class="filter-bar"><div class="button-row"><span class="tag">duplicate isolation</span><span class="tag">conflict evidence</span></div><input class="filter-input" aria-label="예약 필터" placeholder="예약자·객실·채널 검색" value="${escapeHtml(state.filters.reservation)}" data-filter="reservation" /></div><div class="card table-card"><div class="table-scroll"><table class="data-table"><thead><tr><th>예약</th><th>객실</th><th>숙박</th><th>상태</th><th>접근 자격</th><th>다음 조치</th></tr></thead><tbody>${rows.map((item) => `<tr data-row="reservation"><td><strong>${escapeHtml(item.guest)}</strong><div class="muted">#${escapeHtml(item.id)} · ${escapeHtml(item.source)}</div></td><td>${escapeHtml(item.room_name)}</td><td>${escapeHtml(item.checkin)}<br><span class="muted">→ ${escapeHtml(item.checkout)}</span></td><td>${pill(item.status, ({ pending: "대기", confirmed: "확정", checked_in: "체크인", checked_out: "체크아웃", conflict: "충돌 격리" }[item.status] || item.status))}</td><td>${item.door_code ? `<span class="code-chip">${escapeHtml(item.door_code)}</span><div class="muted">${escapeHtml(item.door_code_valid_until)}</div>` : `<span class="muted">${escapeHtml(item.door_status || "미발급")}</span>`}</td><td>${renderReservationAction(item)}</td></tr>`).join("")}</tbody></table></div></div>`;
}

function deviceRoom(device) {
  const room = array(state.data.rooms).find((item) => item.id === device.room_id || array(item.devices).some((child) => child.id === device.id));
  return room?.name || device.room_name || "공용부";
}
function mqttTrace(message) {
  const payload = escapeHtml(JSON.stringify(message.payload || {}).slice(0, 180));
  const replay = message.replayed === true;
  return `<article class="trace-card"><div class="trace-topic"><strong>${escapeHtml(message.topic)}</strong>${pill(message.ack_state, message.ack_state || "observed")}</div><div class="trace-meta"><span>${escapeHtml(message.direction)}</span><span>QoS ${number(message.qos, 0, 0, 2)}</span><span>${escapeHtml(message.correlation_id || "NO-CORRELATION")}</span><span>retry ${number(message.retry_count, 0, 0)}</span><span>replay ${replay ? "yes" : "no"}</span><span>retained ${message.retained ? "yes" : "no"}</span></div><code>${payload}</code></article>`;
}
function renderDevices() {
  const lab = state.data.deviceLab || {};
  const devices = array(lab.devices).length ? array(lab.devices) : array(state.data.rooms).flatMap((room) => array(room.devices));
  const query = state.filters.device.trim().toLocaleLowerCase("ko-KR");
  const rows = devices.filter((item) => includesQuery([item.id, item.name, item.type, item.protocol, deviceRoom(item), item.state?.firmware, item.state?.profile?.name], query));
  const types = new Set(devices.map((item) => item.type)).size;
  const protocols = array(lab.protocols).length || new Set(devices.map((item) => item.protocol)).size;
  const proofs = [["MVP 구현", "장치 검증·MQTT", `${devices.length} demonstrator profiles · ${types} types · ${protocols} protocols`], ["SIMULATED ADAPTER", "전달 증거", "QoS·correlation·ACK·retry·replay·retained"], ["DESIGN READY", "실장치 회귀", "firmware/profile/last-seen validation matrix"]];
  return `${screenIntro("장치 검증·MQTT", "인벤토리부터 메시지 전달 증거까지 한 화면에서 검증합니다.", `<span class="tag">${escapeHtml(lab.validation_summary?.mode || "DEMONSTRATOR PROFILES")}</span>`, proofs)}<div class="filter-bar"><span class="tag">passed ${number(lab.validation_summary?.passed, 0, 0)} · attention ${number(lab.validation_summary?.attention, 0, 0)}</span><input class="filter-input" aria-label="장치 필터" placeholder="장치·타입·프로토콜 검색" value="${escapeHtml(state.filters.device)}" data-filter="device" /></div><div class="two-col device-layout"><div class="card table-card"><div class="table-scroll"><table class="data-table device-table"><thead><tr><th>장치</th><th>객실</th><th>상태</th><th>프로필</th><th>펌웨어</th><th>last seen</th><th>desired</th><th>reported</th><th>검증</th></tr></thead><tbody>${rows.map((item) => { const twin = item.state?.twin || {}; return `<tr data-row="device"><td><strong>${escapeHtml(item.name)}</strong><div class="muted">${escapeHtml(item.id)}</div></td><td>${escapeHtml(deviceRoom(item))}</td><td>${pill(item.status)}<div class="muted">${escapeHtml(item.status || "unknown")}</div></td><td><span class="tag">${escapeHtml(item.type)}</span><div class="muted">${escapeHtml(item.protocol)} · ${escapeHtml(item.state?.profile?.version || item.state?.profile_version || "-")}</div></td><td>${escapeHtml(item.state?.firmware || "-")}</td><td>${dateTime(item.state?.last_seen)}</td><td class="twin-cell"><code>desired ${escapeHtml(JSON.stringify(twin.desired || {}))}</code></td><td class="twin-cell"><code>reported ${escapeHtml(JSON.stringify(twin.reported || {}))}</code></td><td>${pill(item.state?.validation?.status || "ready", item.state?.validation?.status || "metadata optional")}</td></tr>`; }).join("")}</tbody></table></div></div><div class="card trace-panel"><div class="card-header"><div><h3>MQTT trace envelope</h3><small>compact payload preview</small></div><span class="tag">LOCAL SIMULATOR</span></div>${array(lab.mqtt).length ? array(lab.mqtt).map(mqttTrace).join("") : `<div class="empty">시나리오 실행 후 trace가 표시됩니다.</div>`}</div></div>`;
}

function renderEvents() {
  const query = state.filters.event.trim().toLocaleLowerCase("ko-KR");
  const rows = array(state.data.events).filter((item) => includesQuery([item.kind, item.message, item.actor, item.result, item.room_id, item.metadata?.correlation_id, item.metadata?.case_id], query));
  const proofs = [["MVP 구현", "상관 감사 추적", "correlation ID · actor · result · timestamp"], ["SIMULATED ADAPTER", "케이스 증거", "장치/연동/복구 제어의 단일 timeline"], ["DESIGN READY", "감사 보관", "RBAC·보존정책·외부 SIEM 경계"]];
  return `${screenIntro("상관 감사 추적", "사건과 제어 결과를 상관 ID로 연결해 설명 가능한 이력을 만듭니다.", `<span class="tag">${rows.length}/${array(state.data.events).length} 표시</span>`, proofs)}<div class="filter-bar"><span class="tag">case · control · adapter evidence</span><input class="filter-input" aria-label="이벤트 필터" placeholder="이벤트·객실·작업자·상관 ID" value="${escapeHtml(state.filters.event)}" data-filter="event" /></div><div class="card table-card"><div class="table-scroll"><table class="data-table"><thead><tr><th>시각</th><th>유형</th><th>객실</th><th>내용</th><th>요청자/결과</th><th>상관 ID</th></tr></thead><tbody>${rows.map((item) => `<tr data-row="event"><td class="muted">${dateTime(item.created_at)}</td><td>${pill(item.severity, item.kind)}</td><td>${escapeHtml(item.room_id || "공통")}</td><td><strong>${escapeHtml(item.message)}</strong></td><td>${escapeHtml(item.actor)}<div class="muted">${escapeHtml(item.result)}</div></td><td><code>${escapeHtml(item.metadata?.correlation_id || item.metadata?.topic || "자동 기록")}</code></td></tr>`).join("")}</tbody></table></div></div>`;
}

function renderAnalytics() {
  const energy = state.data.energy || {};
  const pricing = state.data.pricing || {};
  const series = array(energy.series);
  const max = Math.max(...series.map((item) => number(item.electricity)), 1);
  const proofs = [["MVP 구현", "에너지·가격 가드레일", "시간/객실 roll-up · 전기/가스/수도"], ["SIMULATED ADAPTER", "이상 신호", "누수·전력 급증을 운영 증거로 재생"], ["DESIGN READY", "설명 가능한 가격", "비용 신호의 자동 가격 반영 차단"]];
  const waterStatus = energy.water_status ? escapeHtml(energy.water_status) : "미제공 · metadata optional";
  return `${screenIntro("에너지·가격 가드레일", "운영 이상을 집계하고 추천 가격과 자동 조치 사이에 안전 경계를 둡니다.", `<span class="tag">${escapeHtml(pricing.status || "DESIGN DEMO")}</span>`, proofs)}<div class="card water-status"><span>수도 안전 상태 · <code>water_status</code></span><strong>${waterStatus}</strong></div><div class="two-col"><div class="card chart-card"><h3>시간별 전기 사용량</h3><p>property → room roll-up</p><div class="bar-chart">${series.map((item) => `<div class="bar-group"><div class="bar" style="height:${number(item.electricity / max * 100, 8, 8, 100)}%" title="${fixed(item.electricity, 2)} kWh"></div><small>${time(item.captured_at)}</small></div>`).join("")}</div><div class="legend"><span>전기 ${fixed(energy.totals?.electricity, 2)} kWh</span><span>가스 ${fixed(energy.totals?.gas, 2)}㎥</span><span>수도 ${fixed(energy.totals?.water, 2)}㎥</span></div></div><div class="card chart-card"><div class="card-header compact"><div><h3>설명 가능한 추천</h3><small>자동 명령이 아닌 의사결정 지원</small></div><span class="tag">HUMAN GUARDRAIL</span></div><div class="pricing-hero"><div><strong>${won(pricing.recommended_price)}</strong><small>시연 추천값</small></div><div class="confidence">${fixed(number(pricing.confidence, 0, 0, 1) * 100, 0)}%<small>confidence</small></div></div><div class="signal-list">${array(pricing.signals).map((signal) => `<div class="signal"><span>${escapeHtml(signal.label)} · ${escapeHtml(signal.value)}</span><b>${escapeHtml(signal.impact)}</b></div>`).join("")}</div><div class="explanation">${escapeHtml(pricing.explanation)}</div></div></div><div class="section-heading"><h2>객실별 사용량 Roll-up</h2><small>property → room · API by_room</small></div><div class="card table-card"><div class="table-scroll"><table class="data-table energy-table"><thead><tr><th>객실</th><th>전기</th><th>가스</th><th>수도</th><th>해석</th></tr></thead><tbody>${array(energy.by_room).map((row) => `<tr data-energy-room="${escapeHtml(row.room_id)}"><td><strong>객실 ${escapeHtml(row.room_id)}</strong></td><td>${fixed(row.electricity)} kWh</td><td>${fixed(row.gas)} ㎥</td><td>${fixed(row.water)} ㎥</td><td class="muted">${number(row.electricity) > 4 ? "사용량 상위 · 점검 후보" : "기준 범위"}</td></tr>`).join("") || `<tr><td colspan="5" class="empty">객실별 사용량 metadata가 제공되지 않았습니다.</td></tr>`}</tbody></table></div></div><div class="section-heading"><h2>이상 감지 증거</h2><small>automatic action guardrail</small></div><div class="anomaly-grid">${array(energy.anomalies).length ? array(energy.anomalies).map((item) => `<article class="card anomaly-card"><span class="tag">${escapeHtml(item.marker)}</span><strong>객실 ${escapeHtml(item.room_id)} · ${escapeHtml(item.metric)}</strong><small>${number(item.value)} · ${dateTime(item.captured_at)}</small></article>`).join("") : `<div class="card empty">현재 이상 신호가 없습니다.</div>`}</div>`;
}

function renderAI() {
  const ai = state.data.ai || {};
  const proofs = [["MVP 구현", "로컬 AI 의사결정", "active-case context · grounded answer · tool plan"], ["SIMULATED ADAPTER", "ON-PREMISE RAG", "문서 citations/pages · confidence · 외부 전송 없음"], ["DESIGN READY", "Human approval", "safety decisions · high-risk action boundary"]];
  const draft = state.aiDraft ?? ai.query ?? "";
  return `${screenIntro("로컬 AI 의사결정", "근거·신뢰도·도구 계획·승인 경계를 함께 제시합니다.", `<span class="tag">confidence ${fixed(number(ai.confidence, 0, 0, 1) * 100, 0)}%</span>`, proofs)}<div class="ai-layout"><div><div class="ai-banner"><span class="eyebrow">${escapeHtml(ai.mode || "ON-PREMISE RAG / SIMULATED")}</span><h2>근거 기반 Operations Assistant</h2><p>${escapeHtml(ai.safe_boundary || "외부 API 호출 없음 · 최종 실행은 사람 승인")}</p><form class="query-form" data-ai-form><input name="query" data-ai-query data-focus-intent="ai-query" aria-label="AI 운영 질의" value="${escapeHtml(draft)}" placeholder="운영 질문 입력"><button data-focus-intent="ai-submit"${busyAttr("ai:query")}>분석</button></form></div><div class="card ai-answer"><h3>분석 결과</h3><div class="answer-text">${escapeHtml(ai.answer || "운영 컨텍스트를 준비하고 있습니다.")}</div><div class="source-list">${array(ai.sources).map((source) => `<article class="source"><strong>${escapeHtml(source.title)} · p.${escapeHtml(source.page)}</strong><small>${escapeHtml(source.snippet)}</small></article>`).join("")}</div></div></div><div class="stack"><div class="card ai-answer"><h3>Tool plan</h3><div class="action-list">${array(ai.tool_plan).map((item) => `<div class="ai-action"><span class="step-number">${number(item.step, 0, 0)}</span><div><strong>${escapeHtml(item.tool)}</strong><div class="muted">${escapeHtml(item.decision)}</div></div></div>`).join("")}</div></div><div class="card ai-answer"><h3>Safety decisions</h3>${array(ai.safety_decisions).map((item) => `<div class="safety-row"><strong>${escapeHtml(item.decision)}</strong>${pill(item.status, item.status)}</div>`).join("")}<div class="section-heading"><h2>활성 케이스</h2><small>context only</small></div>${array(ai.active_cases).map((item) => `<div class="source"><strong>${escapeHtml(item.title)}</strong><small>${escapeHtml(item.correlation_id)}</small></div>`).join("") || `<div class="muted">활성 케이스 없음</div>`}</div></div></div>`;
}

function jobCard(job) {
  return `<article class="queue-row"><div><strong>${escapeHtml(job.category || job.kind)}</strong><small>${escapeHtml(job.target || job.subject)} · ${escapeHtml(job.summary || job.detail)}</small></div><div>${pill(job.state)}<code>${escapeHtml(job.correlation_id)}</code><small>attempt ${number(job.attempts, 0, 0)}</small></div></article>`;
}
function renderIntegrations() {
  const proofs = [["MVP 구현", "복원력 있는 연동", "operation/recovery queue · correlation evidence"], ["SIMULATED ADAPTER", "교체 가능한 계약", "latency·retry·attention · circuit_state metadata는 제공 시 표시"], ["DESIGN READY", "벤더 연결", "credential 주입과 certification은 운영 단계"]];
  return `${screenIntro("복원력 있는 연동", "벤더 계정 없이도 adapter 실패·재시도·복구 계약을 증명합니다.", `<span class="tag">${array(state.data.operations).length} queue jobs</span>`, proofs)}<div class="integration-grid">${array(state.data.integrations).map((item) => `<article class="card integration-card"><div class="integration-card-head"><div><h3>${escapeHtml(item.name)}</h3><p>${escapeHtml(item.category)}</p></div>${pill(item.status)}</div><div class="integration-meta"><div><label>모드</label><strong>${escapeHtml(item.mode)}</strong></div><div><label>지연</label><strong>${number(item.latency_ms, 0, 0)} ms</strong></div><div><label>재시도</label><strong>${number(item.retry_count, 0, 0)}회</strong></div></div><div class="adapter-note">circuit state: ${item.circuit_state ? escapeHtml(item.circuit_state) : "미제공 · adapter status only"}<br>${item.status === "attention" ? "adapter status attention · 복구 queue 확인 필요" : "adapter status healthy"}</div></article>`).join("")}</div><div class="boundary-flow card"><article><strong>Inbound</strong><small>예약·상태·센서</small></article><b>→</b><article><strong>Core</strong><small>정규화·정합성·감사</small></article><b>→</b><article><strong>Outbound</strong><small>도어락·IoT 제어</small></article></div><div class="section-heading"><h2>Operation / recovery queue</h2><small>retry · replay · attention</small></div><div class="card queue-list">${array(state.data.operations).length ? array(state.data.operations).map(jobCard).join("") : `<div class="empty">대기 중인 복구 작업이 없습니다.</div>`}</div>`;
}

function caseStateEvidence(item) {
  const baseline = caseEvidence[item.id] || "상태·이벤트·복구 증거";
  if (item.state === "ready") return `아직 실행되지 않음 · 예상 증거: ${baseline}`;
  const relatedJobs = array(state.data.operations).filter((job) => job.correlation_id && job.correlation_id === item.correlation_id);
  const relatedMessages = array(state.data.deviceLab?.mqtt || state.data.dashboard?.mqtt).filter((message) => message.correlation_id && message.correlation_id === item.correlation_id);
  const observed = [
    relatedJobs.length ? `queue ${relatedJobs.map((job) => job.state || "unknown").join(",")}` : "queue 없음",
    relatedMessages.length ? `MQTT ${relatedMessages.map((message) => message.ack_state || "observed").join(",")}` : "MQTT 없음",
    item.correlation_id || "correlation 미제공",
  ].join(" · ");
  return item.state === "active" ? `활성 증거 · ${baseline} · ${observed}` : `복구 증거 · API state recovered · ${baseline} · ${observed}`;
}

function renderScenarioLab() {
  const proofs = [["MVP 구현", "시나리오 랩", "ready → active → recovered 상태 전이"], ["SIMULATED ADAPTER", "6 unusual cases", "결정적 trigger/recover와 교차 화면 증거"], ["DESIGN READY", "운영 runbook", "실장치·벤더별 복구 절차 확장"]];
  return `${screenIntro("시나리오 랩", "여섯 가지 비정상 상황을 실행하고 관련 화면에서 증거를 확인합니다.", `<span class="tag">${array(state.data.cases).filter((item) => item.state === "active").length} active</span>`, proofs)}<div class="case-grid">${array(state.data.cases).map((item) => { const operation = item.state === "active" ? "recover" : "trigger"; const disabled = item.state === "recovered"; const key = `case:${item.id}:${operation}`; const firstScreen = item.affected_screens?.[0] === "energy" ? "analytics" : item.affected_screens?.[0] || "overview"; const actionState = disabled ? " disabled" : mutationControlAttr(key); return `<article class="card case-card state-${statusClass(item.state)}" data-case-id="${escapeHtml(item.id)}"><div class="case-head"><div><span class="case-id">${escapeHtml(item.id)}</span><h2>${escapeHtml(item.title)}</h2></div>${pill(item.state)}</div><p>${escapeHtml(caseStateEvidence(item))}</p><dl><div><dt>영향 화면</dt><dd>${array(item.affected_screens).map((screen) => `<span class="tag">${escapeHtml(screen)}</span>`).join(" ")}</dd></div><div><dt>상관 ID</dt><dd><code>${escapeHtml(item.correlation_id)}</code></dd></div></dl><div class="case-actions"><button class="btn" data-nav="${escapeHtml(firstScreen)}" data-case-focus="${escapeHtml(item.id)}">관련 화면</button><button class="btn ${operation === "recover" ? "danger" : "primary"}" data-case-operation="${operation}" data-case="${escapeHtml(item.id)}"${actionState}>${state.busy[key] ? "처리 중" : disabled ? "복구 완료" : state.role === "partner" ? "읽기 전용" : operation === "recover" ? "복구 실행" : "케이스 실행"}</button></div></article>`; }).join("")}</div>`;
}

function requireAdminRole(action) {
  if (state.role === "admin") return true;
  if (state.pendingConfirm) closeModal();
  showToast("관리자 권한이 필요합니다.", `${action} 역할 선택을 관리자로 전환한 후 다시 시도하세요.`, true);
  return false;
}
function requireWritableRole(action) {
  if (state.role !== "partner") return true;
  if (state.pendingConfirm) closeModal();
  showToast("협력사는 읽기 전용입니다.", `${action} 협력사 역할에서는 상태를 변경할 수 없습니다.`, true);
  return false;
}
async function runScenario(step, confirmed = false) {
  if (step === "control") {
    if (!requireAdminRole("원격 조치를 실행하려면")) return false;
    if (!confirmed) {
      showModal("원격 조치 이중 확인", "발표 시나리오의 냉난방 원격 조치를 실행합니다.", "관리자 역할과 명시적 CONFIRM이 필요합니다.", "확인 후 실행", () => runScenario(step, true), { step });
      return false;
    }
  } else if (step === "door") {
    if (!requireAdminRole("도어 접근 자격을 발급하려면")) return false;
  }
  if (!requireWritableRole("발표 시나리오를 실행하려면")) return false;
  const key = `step:${step}`;
  const payload = step === "control" ? { step, confirm_token: "CONFIRM" } : { step };
  let modalFocusTarget = null;
  const result = await withMutation(key, async () => { try { const response = await mutationPost("/api/demo/step", payload); if (step === "control") modalFocusTarget = closeModal({ restoreFocus: false }); showToast(response.message || "시나리오 단계 완료", `${number(response.progress, 0, 0, 100)}% 진행`); await refreshAll({ mutation: true }); if (step === "analyze") state.active = "ai"; return true; } catch (error) { showToast("시나리오 실행 실패", error.message, true); return false; } });
  if (modalFocusTarget) restoreModalFocus(modalFocusTarget);
  return result;
}
async function submitReservationAction(id, action) {
  if (action === "door-code" && !requireAdminRole("도어 접근 자격을 발급하려면")) return false;
  if (!requireWritableRole("예약 상태를 변경하려면")) return false;
  const key = `reservation:${id}`;
  return withMutation(key, async () => { try { await mutationPost(`/api/reservations/${encodeURIComponent(id)}/${encodeURIComponent(action)}`); showToast("예약 흐름이 반영되었습니다.", `${action} · 상태/감사 동기화`); await refreshAll({ mutation: true }); return true; } catch (error) { showToast("예약 처리 실패", error.message, true); return false; } });
}
async function control(roomId, deviceId, action, confirm = false) {
  if (!requireWritableRole("장치 제어를 실행하려면")) return false;
  const key = `control:${roomId}:${deviceId}`;
  return withMutation(key, async () => { try { await mutationPost(`/api/rooms/${encodeURIComponent(roomId)}/devices/${encodeURIComponent(deviceId)}/control`, { action, ...(confirm ? { confirm_token: "CONFIRM" } : {}) }); closeModal(); showToast("원격 제어가 실행되었습니다.", `${action} · correlation/ACK 감사 기록`); await refreshAll({ mutation: true }); return true; } catch (error) { showToast("원격 제어 실패", error.message, true); return false; } });
}
async function injectIncident(roomId) {
  if (!requireWritableRole("이상 이벤트를 생성하려면")) return false;
  const key = `incident:${roomId}`;
  return withMutation(key, async () => {
    try {
      await mutationPost(`/api/rooms/${encodeURIComponent(roomId)}/incident`, { kind: state.incidentKinds[roomId] || "temperature" });
      showToast("MQTT 이상 이벤트 수신", "객실 트윈과 감사 이력이 갱신되었습니다.");
      await refreshAll({ mutation: true });
      return true;
    } catch (error) { showToast("이벤트 생성 실패", error.message, true); return false; }
  });
}
async function runCase(caseId, operation, confirmed = false) {
  if (caseId === "water_leak" && operation === "recover") {
    if (!requireAdminRole("누수 복구를 실행하려면")) return false;
    if (!confirmed) {
      showModal("고위험 누수 복구", "스마트 밸브 차단과 누수 복구를 실행합니다.", "관리자 역할과 명시적 CONFIRM이 필요합니다.", "관리자로 복구", () => runCase(caseId, operation, true), { caseFocus: caseId });
      return false;
    }
  }
  if (!requireWritableRole("이상 케이스를 변경하려면")) return false;
  const key = `case:${caseId}:${operation}`;
  let modalFocusTarget = null;
  const result = await withMutation(key, async () => {
    try {
      const payload = caseId === "water_leak" && operation === "recover" ? { confirm_token: "CONFIRM" } : {};
      await mutationPost(`/api/demo/cases/${encodeURIComponent(caseId)}/${encodeURIComponent(operation)}`, payload);
      if (caseId === "water_leak" && operation === "recover") modalFocusTarget = closeModal({ restoreFocus: false });
      showToast(operation === "trigger" ? "이상 케이스가 활성화되었습니다." : "복구 증거가 기록되었습니다.", `${caseId} · 관련 화면을 새로고침했습니다.`);
      await refreshAll({ mutation: true });
      return true;
    } catch (error) { showToast(operation === "trigger" ? "케이스 실행 실패" : "케이스 복구 실패", error.message, true); return false; }
  });
  if (modalFocusTarget) restoreModalFocus(modalFocusTarget);
  return result;
}

document.addEventListener("click", async (event) => {
  const nav = event.target.closest("[data-nav]"); if (nav) { state.active = nav.dataset.nav; render(); return; }
  const step = event.target.closest("[data-step]"); if (step) { await runScenario(step.dataset.step); return; }
  const room = event.target.closest("[data-room]"); if (room) { state.selectedRoom = Number(room.dataset.room); state.active = "rooms"; render(); return; }
  const reservation = event.target.closest("[data-res-action]"); if (reservation) { await submitReservationAction(reservation.dataset.resId, reservation.dataset.resAction); return; }
  const incident = event.target.closest("[data-incident]"); if (incident) { await injectIncident(incident.dataset.incident); return; }
  const controlButton = event.target.closest("[data-control]"); if (controlButton) { const { control: action, roomId, deviceId } = controlButton.dataset; if (["cooling_on", "door_unlock", "power_cycle"].includes(action)) showModal("원격 제어 이중 확인", `객실 ${roomId} 장치에 ${action} 명령을 전송합니다.`, "역할·정책·장치 ACK를 확인한 뒤 실행합니다.", "확인 후 실행", () => control(roomId, deviceId, action, true), { control: action, roomId, deviceId }); else await control(roomId, deviceId, action); return; }
  const caseButton = event.target.closest("[data-case-operation]"); if (caseButton) { await runCase(caseButton.dataset.case, caseButton.dataset.caseOperation); return; }
  if (event.target.closest("[data-modal-cancel]")) { closeModal(); return; }
  if (event.target.closest("[data-modal-confirm]")) await confirmModal();
});
document.addEventListener("input", (event) => { if (event.target.matches("[data-ai-query]")) { state.aiDraft = event.target.value || ""; return; } if (!event.target.matches("[data-filter]")) return; const key = event.target.dataset.filter; if (Object.hasOwn(state.filters, key)) { state.filters[key] = event.target.value || ""; render(); } });
document.addEventListener("change", (event) => { if (event.target.matches("[data-incident-kind]")) state.incidentKinds[event.target.dataset.incidentKind] = event.target.value; });
document.addEventListener("keydown", (event) => {
  if (!state.pendingConfirm) return;
  if (event.key === "Escape") { event.preventDefault?.(); closeModal(); return; }
  if (event.key !== "Tab") return;
  const root = document.getElementById("modal-root");
  const controls = Array.from(root.querySelectorAll?.("button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex='-1'])") || []).filter((node) => !node.disabled);
  if (!controls.length) { event.preventDefault?.(); return; }
  const first = controls[0];
  const last = controls[controls.length - 1];
  if (event.shiftKey && (document.activeElement === first || !root.contains?.(document.activeElement))) { event.preventDefault?.(); last.focus?.(); }
  else if (!event.shiftKey && (document.activeElement === last || !root.contains?.(document.activeElement))) { event.preventDefault?.(); first.focus?.(); }
});
document.addEventListener("submit", async (event) => { if (!event.target.matches("[data-ai-form]")) return; event.preventDefault(); const visibleQuery = event.target.querySelector?.("[data-ai-query]")?.value; const query = String(visibleQuery ?? new FormData(event.target).get("query") ?? state.aiDraft ?? ""); state.aiDraft = query; await withMutation("ai:query", async () => { try { state.data.ai = await post("/api/ai/query", { query }); render(); showToast("로컬 AI 분석 완료", "근거·confidence·tool plan을 갱신했습니다."); } catch (error) { showToast("AI 분석 실패", error.message, true); } }); });
document.getElementById("role-select").addEventListener("change", (event) => { if (state.pendingConfirm && event.target.value !== "admin") closeModal({ restoreFocus: false }); state.role = event.target.value; showToast("역할이 변경되었습니다.", `${event.target.options[event.target.selectedIndex].text} · RBAC 적용`); render(); });

async function init() {
  try { await refreshAll(); }
  catch (error) { document.getElementById("view").innerHTML = `<div class="card empty"><strong>LOCAL API에 연결할 수 없습니다.</strong><p>${escapeHtml(error.message)}</p><p><code>python run.py</code>로 데모 서버를 시작하세요.</p></div>`; }
}
init();
setInterval(() => { if (!document.hidden && !state.mutationCount) refreshAll().catch(() => {}); }, 8000);
