const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

const hostile = "<img src=x onerror=alert(1)>";
const escapedHostile = "&lt;img src=x onerror=alert(1)&gt;";
const hostileAttribute = '101-hvac" autofocus onfocus="alert(1)';
const rooms = [
  {
    id: 101, name: "A동 101호", room_type: "스탠다드", status: "occupied", occupancy: "occupied",
    temperature: 22.4, humidity: 46, power_kw: 1.8, energy_today: 12.6, open_issues: 0,
    devices: [
      { id: hostileAttribute, name: hostile, type: "hvac", status: "online", battery: 100, signal: 93, protocol: "MQTT", state: { firmware: "2.3.1", profile_version: "HVAC-2.0", last_seen: "2026-08-01T00:00:00+09:00", validation: { status: "passed", suite: "regression-24" }, twin: { desired: { temperature: 22 }, reported: { temperature: 22.4 } } } },
      { id: "101-lock", name: "스마트 도어락", type: "door_lock", status: "online", battery: 88, signal: 86, protocol: "BLE", state: { firmware: "1.8.0", profile_version: "LOCK-1.4", last_seen: "2026-08-01T00:00:00+09:00", validation: { status: "passed" }, twin: { desired: { locked: true }, reported: { locked: true } } } },
    ],
  },
  {
    id: 102, name: "A동 102호", room_type: "스탠다드", status: "ready", occupancy: "vacant",
    temperature: 21.1, humidity: 43, power_kw: 0.8, energy_today: 6.2, open_issues: 0,
    devices: [
      { id: "102-light", name: "객실 조명", type: "light", status: "online", battery: 100, signal: 97, protocol: "Zigbee", state: { firmware: "3.1.0", profile_version: "LIGHT-3.0", last_seen: "2026-08-01T00:00:00+09:00", validation: { status: "passed" }, twin: { desired: { power: true }, reported: { power: true } } } },
      { id: "102-mmwave", name: "mmWave 재실 센서", type: "occupancy", status: "online", battery: 100, signal: 91, protocol: "Matter", state: {} },
      { id: "102-gateway", room_id: 102, name: "객실 엣지 게이트웨이", type: "gateway", status: "offline", battery: 100, signal: 99, protocol: "MQTT", state: { firmware: "6.2.0", profile: { name: "gateway-demo-v1", version: "1.0", provenance: "DEMONSTRATOR" }, last_seen: "2026-08-01T00:00:00+09:00", validation: { status: "attention", suite: "deterministic-simulator" }, twin: { desired: { connected: true, queue_depth: 0 }, reported: { connected: false, queue_depth: 2 } } } },
      { id: "102-leak", room_id: 102, name: "누수 센서", type: "leak_sensor", status: "online", battery: 96, signal: 92, protocol: "Zigbee", state: { firmware: "2.0.1", profile: { name: "leak_sensor-demo-v1", version: "1.0", provenance: "DEMONSTRATOR" }, last_seen: "2026-08-01T00:00:00+09:00", validation: { status: "passed", suite: "deterministic-simulator" }, twin: { desired: { leak: false }, reported: { leak: true } } } },
    ],
  },
];

const dashboardRooms = rooms.map(({ devices, ...room }) => room);
const reservations = [
  { id: 1001, guest: hostile, room_name: "B동 203호", room_status: "ready", checkin: "2026-08-02", checkout: "2026-08-04", status: "pending", source: "CMS", door_code: null, door_status: "미발급" },
  { id: 1002, guest: "이**", room_name: "A동 101호", room_status: "occupied", checkin: "2026-08-01", checkout: "2026-08-03", status: "checked_in", source: "PMS", door_code: "731204", door_code_valid_until: "2026-08-02T05:00:00+00:00", door_status: "발급됨" },
  { id: 1003, guest: "박**", room_name: "A동 102호", room_status: "ready", checkin: "2026-08-03", checkout: "2026-08-05", status: "confirmed", source: "OTA/CMS", door_code: null, door_code_valid_until: null, door_status: "미발급" },
];
const events = [
  { id: 1, kind: "unusual_case", severity: "critical", room_id: 101, message: hostile, actor: "scenario-lab", result: "open", created_at: "2026-08-01T00:00:00+09:00", metadata: { correlation_id: "CASE-WATER-001", case_id: "water_leak" } },
  { id: 2, kind: "sync", severity: "info", room_id: null, message: "PMS 동기화 완료", actor: "sync-worker", result: "success", created_at: "2026-08-01T00:01:00+09:00" },
];
const cases = [
  { id: "duplicate_booking", title: "Duplicate OTA booking", severity: "high", affected_screens: ["reservations", "integrations", "events"], state: "ready", correlation_id: "CASE-DUPLICATE-BOOKING" },
  { id: "door_timeout", title: "Door-lock timeout", severity: "high", affected_screens: ["reservations", "integrations", "events"], state: "ready", correlation_id: "CASE-DOOR-TIMEOUT" },
  { id: "gateway_offline", title: "Gateway offline", severity: "critical", affected_screens: ["devices", "integrations", "events"], state: "active", correlation_id: "CASE-GATEWAY-OFFLINE" },
  { id: "occupancy_mismatch", title: "Occupancy mismatch", severity: "high", affected_screens: ["rooms", "events", "ai"], state: "ready", correlation_id: "CASE-OCCUPANCY-MISMATCH" },
  { id: "water_leak", title: "Water leak", severity: "critical", affected_screens: ["rooms", "devices", "energy", "events"], state: "ready", correlation_id: "CASE-WATER-LEAK" },
  { id: "energy_spike", title: "Energy spike", severity: "high", affected_screens: ["analytics", "rooms", "ai"], state: "recovered", correlation_id: "CASE-ENERGY-SPIKE" },
];
const mqtt = [
  { topic: "hotel/room/203/gateway/recovery", direction: "server→device", qos: 2, transport: "LOCAL MQTT SIMULATOR", ack_state: "replayed", correlation_id: "CASE-GATEWAY-OFFLINE", retry_count: 1, replayed: true, retained: false, payload: { connected: true, queue_depth: 0, source: hostile }, created_at: "2026-08-01T00:00:00+09:00" },
  { topic: "hotel/room/101/incident/temperature", direction: "device→server", qos: 2, transport: "LOCAL MQTT SIMULATOR", ack_state: "observed", correlation_id: "INCIDENT-101-0001", retry_count: 0, replayed: false, retained: true, payload: { kind: "temperature", value: 29.8 }, created_at: "2026-08-01T00:00:01+09:00" },
];
const jobs = [{ id: 1, kind: "store_forward", subject: "102-gateway", state: "queued", attempts: 1, correlation_id: "CASE-GATEWAY-OFFLINE", detail: "게이트웨이 복구 후 명령 재생", updated_at: "2026-08-01T00:00:00+09:00" }];
const integrations = [{ id: "pms", name: hostile, category: "예약", status: "attention", mode: "SIMULATED ADAPTER", latency_ms: 15, retry_count: 2, last_sync: "2026-08-01T00:00:00+00:00" }];

const fixtures = {
  "/api/dashboard": {
    kpis: { rooms_total: 2, rooms_occupied: 1, rooms_attention: 0, devices_online: 5, devices_total: 6, energy_today: 18.8, occupancy_rate: 50, audit_events: 2, cases_active: 1, jobs_open: 1 },
    rooms: dashboardRooms, alerts: events, integrations, scenario: { step: "reset", progress: 0 }, mqtt, active_cases: [cases[2]], operation_jobs: jobs,
  },
  "/api/rooms": rooms,
  "/api/reservations": reservations,
  "/api/events?limit=80": events,
  "/api/integrations": integrations,
  "/api/energy": { series: [{ captured_at: "2026-08-01T00:00:00+09:00", electricity: 1.4, gas: 0.1, water: 0.2 }], totals: { electricity: 1.4, gas: 0.1, water: 0.2 }, by_room: [{ room_id: 101, electricity: 1.4, gas: 0.1, water: 0.2 }], anomalies: [{ room_id: 101, metric: "water", value: 3.2, marker: "water_leak", captured_at: "2026-08-01T00:00:00+09:00" }], water_status: "leak_detected", active_cases: [cases[4]], unit: { electricity: "kWh", gas: "㎥", water: "㎥" } },
  "/api/pricing": { status: "DESIGN DEMO", recommended_price: 100000, confidence: 0.9, signals: [{ label: "에너지 비용", value: "비정상 부하 감지", impact: "자동반영 차단" }], explanation: hostile },
  "/api/ai/context": { query: hostileAttribute, mode: "ON-PREMISE RAG / SIMULATED", answer: hostile, sources: [{ title: "객실 장애대응 절차서", page: 12, snippet: hostile }], recommended_actions: [{ label: "객실 확인", priority: "P1", action: "cooling_on" }], confidence: 0.86, tool_plan: [{ step: 1, tool: "digital_twin", decision: "reported/desired 상태 비교" }], active_cases: [cases[2]], safety_decisions: [{ decision: "no_autonomous_high_risk_control", status: "enforced" }], safe_boundary: "외부 API 호출 없음" },
  "/api/demo/cases": cases,
  "/api/operations": jobs,
  "/api/device-lab": { devices: rooms.flatMap((room) => room.devices), protocols: ["BLE", "MQTT", "Matter", "Zigbee"], validation_summary: { passed: 3, attention: 1, mode: "DEMONSTRATOR PROFILES" }, mqtt, operation_jobs: jobs, active_cases: [cases[2]] },
};

function element(id = "") {
  return {
    id, innerHTML: "", textContent: "", value: id === "role-select" ? "operator" : "", selectedIndex: 0, isConnected: true,
    options: [{ text: "운영자" }], dataset: {}, className: "", disabled: false, inert: false, attributes: {}, children: [], matchers: [],
    classList: { toggle() {} },
    addEventListener(type, handler) { this.listeners ||= {}; this.listeners[type] = handler; },
    setAttribute(name, value) { this.attributes[name] = String(value); },
    removeAttribute(name) { delete this.attributes[name]; },
    appendChild(node) { this.children.push(node); }, remove() {}, focus() { if (this.isConnected && !this.disabled) document.activeElement = this; },
    matches(selector) { return this.matchers.includes(selector); },
    querySelector() { return null; }, querySelectorAll() { return []; }, contains(node) { return this.children.includes(node); },
  };
}

const elements = new Map(["app-shell", "view", "page-title", "role-select", "toast-root", "modal-root"].map((id) => [id, element(id)]));
const postCalls = [];
const documentListeners = {};
const returnFocus = element("return-focus");
const modalCancel = element("modal-cancel");
modalCancel.dataset = { modalCancel: "" };
const modalConfirm = element("modal-confirm");
modalConfirm.dataset = { modalConfirm: "" };
const modalFocusables = [modalCancel, modalConfirm];
elements.get("modal-root").querySelector = (selector) => selector === "[data-modal-confirm]" ? modalConfirm : modalCancel;
elements.get("modal-root").querySelectorAll = () => modalFocusables.filter((node) => !node.disabled);
elements.get("modal-root").contains = (node) => modalFocusables.includes(node);
const navElements = ["overview", "rooms", "reservations", "devices", "events", "analytics", "ai", "integrations", "lab"].map((key) => { const node = element(`nav-${key}`); node.dataset.nav = key; return node; });
const createdNodes = [];
const timers = [];
let focusTargets = [];
const document = {
  hidden: false,
  activeElement: returnFocus,
  getElementById(id) { return elements.get(id) || element(id); },
  querySelectorAll(selector) { return selector === "[data-nav]" ? navElements : focusTargets; },
  addEventListener(type, handler) { documentListeners[type] = handler; },
  createElement() { const node = element(); createdNodes.push(node); return node; },
};
elements.get("view").contains = (node) => Boolean(node?.inView && node.isConnected);
elements.get("view").querySelectorAll = () => focusTargets;
let viewHtml = "";
Object.defineProperty(elements.get("view"), "innerHTML", {
  get() { return viewHtml; },
  set(value) {
    viewHtml = value;
    if (document.activeElement?.inView) document.activeElement.isConnected = false;
  },
});
let releaseCaseTrigger;
let delayNextDashboard = false;
let releaseDashboard;
const response = (body) => ({ ok: true, json: async () => body });
const context = vm.createContext({
  console, document,
  FormData: class FormData { constructor(form) { this.form = form; } get() { return this.form?.queryValue ?? "fixture query"; } },
  setInterval() { return 0; }, setTimeout(callback) { timers.push(callback); return timers.length; },
  fetch: async (path, options = {}) => {
    if (options.method === "POST") postCalls.push({ path, options });
    if (path === "/api/dashboard" && delayNextDashboard) {
      delayNextDashboard = false;
      return new Promise((resolve) => { releaseDashboard = () => resolve(response({ ...fixtures[path], marker: "stale" })); });
    }
    if (path === "/api/demo/cases/gateway_offline/trigger") {
      return new Promise((resolve) => { releaseCaseTrigger = () => resolve(response({ success: true, data: cases[2] })); });
    }
    return response(fixtures[path] || { success: true, data: {} });
  },
});

vm.runInContext(fs.readFileSync("web/app.js", "utf8"), context, { filename: "web/app.js" });

function renderView(key) {
  vm.runInContext(`state.active = ${JSON.stringify(key)}; render();`, context);
  return elements.get("view").innerHTML;
}

function rowCount(html) { return (html.match(/<tr data-row=/g) || []).length; }
function caseCard(html, id) { return html.match(new RegExp(`<article[^>]*data-case-id="${id}"[\\s\\S]*?</article>`))?.[0] || ""; }
function input(filter, value) {
  documentListeners.input({ target: { matches: (selector) => selector === "[data-filter]", dataset: { filter }, value } });
}
function runTimers() { while (timers.length) timers.shift()(); }

(async () => {
  await new Promise((resolve) => setImmediate(resolve));
  await new Promise((resolve) => setImmediate(resolve));

  const shell = fs.readFileSync("web/index.html", "utf8");
  assert.match(shell, /v0\.2 · 2026\.08/);
  assert.match(shell, /AIoT Hospitality Control/);
  assert.match(shell, /YOnLab Engineering Demo/);
  assert.match(shell, /LOCAL API/);
  assert.match(shell, /SIMULATED ADAPTERS/);
  assert.equal((shell.match(/data-nav=/g) || []).length, 9);
  assert.match(shell, /id="toast-root"[^>]*role="status"[^>]*aria-live="polite"/);
  assert.doesNotMatch(shell, /id="view"[^>]*aria-live=/, "the whole changing view must not be announced as a live region");

  const expectedHeadings = {
    overview: "운영 오케스트레이션", rooms: "객실 디지털 트윈", reservations: "예약 정합성",
    devices: "장치 검증·MQTT", events: "상관 감사 추적", analytics: "에너지·가격 가드레일",
    ai: "로컬 AI 의사결정", integrations: "복원력 있는 연동", lab: "시나리오 랩",
  };
  for (const [key, heading] of Object.entries(expectedHeadings)) {
    const html = renderView(key);
    assert.ok(html.length > 100, `${key} must render a substantial screen`);
    assert.ok(html.includes(heading), `${key} must render its proof-specific heading`);
    for (const level of ["MVP 구현", "SIMULATED ADAPTER", "DESIGN READY"]) assert.ok(html.includes(level), `${key} must label ${level}`);
    assert.equal(html.includes(hostile), false, `${key} must not render hostile fixture markup`);
  }
  assert.equal(navElements.find((node) => node.dataset.nav === "lab").attributes["aria-current"], "page", "active navigation must expose aria-current");
  assert.equal(navElements.filter((node) => node.attributes["aria-current"] === "page").length, 1);

  const roomAttributeHtml = renderView("rooms");
  assert.equal(roomAttributeHtml.includes(hostileAttribute), false, "hostile device IDs must not break data attributes");
  assert.ok(roomAttributeHtml.includes("&quot; autofocus onfocus=&quot;"));
  const aiAttributeHtml = renderView("ai");
  assert.equal(aiAttributeHtml.includes(`value="${hostileAttribute}"`), false, "hostile input values must remain escaped");
  assert.ok(aiAttributeHtml.includes("&quot; autofocus onfocus=&quot;"));

  const analyticsHtml = renderView("analytics");
  assert.match(analyticsHtml, /data-energy-room="101"/);
  assert.ok(analyticsHtml.includes("1.4 kWh") && analyticsHtml.includes("0.1 ㎥") && analyticsHtml.includes("0.2 ㎥"), "room roll-up must visibly render API by_room values");
  assert.ok(analyticsHtml.includes("water_status") && analyticsHtml.includes("leak_detected"), "analytics must visibly render the API water_status value");
  const integrationHtml = renderView("integrations");
  assert.ok(integrationHtml.includes("미제공 · adapter status only"), "missing circuit state must be shown honestly");
  assert.ok(integrationHtml.includes("circuit_state metadata는 제공 시 표시"), "integration proof must label absent circuit metadata as optional");
  assert.equal(integrationHtml.includes("latency·retry·attention·circuit state"), false, "integration proof must not claim absent circuit metadata");
  assert.equal(integrationHtml.includes("circuit: attention"), false, "health must not be relabelled as circuit state");

  const reservationHtml = renderView("reservations");
  assert.equal(postCalls.length, 0, "rendering must not mutate reservations");
  assert.equal(reservationHtml.includes("[object Promise]"), false);
  assert.equal((reservationHtml.match(/data-res-action=/g) || []).length, 3);
  assert.ok(reservationHtml.includes(escapedHostile));

  const overviewHtml = renderView("overview");
  for (const room of rooms) assert.ok(overviewHtml.includes(`${room.devices.length}개 장치`), `room ${room.id} must show its actual device count`);
  assert.ok(overviewHtml.includes("5/6"), "overview must use actual device totals");

  const labHtml = renderView("lab");
  for (const item of cases) assert.equal((labHtml.match(new RegExp(`data-case-id="${item.id}"`, "g")) || []).length, 1, `${item.id} card must render once`);
  assert.ok(caseCard(labHtml, "duplicate_booking").includes("아직 실행되지 않음"));
  assert.ok(caseCard(labHtml, "gateway_offline").includes("활성 증거"));
  assert.ok(caseCard(labHtml, "gateway_offline").includes("queued"), "active case must include current queue evidence");
  assert.ok(caseCard(labHtml, "energy_spike").includes("복구 증거"));
  assert.ok(caseCard(labHtml, "water_leak").includes("energy"), "water leak must name the energy evidence screen");

  renderView("reservations");
  assert.equal(rowCount(elements.get("view").innerHTML), 3);
  input("reservation", "이**");
  assert.equal(rowCount(elements.get("view").innerHTML), 1);
  input("reservation", "");
  assert.equal(rowCount(elements.get("view").innerHTML), 3);

  const deviceEvidenceHtml = renderView("devices");
  assert.equal(rowCount(deviceEvidenceHtml), 6);
  assert.ok(deviceEvidenceHtml.includes("오프라인"), "device inventory must visibly render offline status");
  assert.ok(deviceEvidenceHtml.includes("desired") && deviceEvidenceHtml.includes("reported"), "device inventory must label both twin sides");
  assert.ok(deviceEvidenceHtml.includes("queue_depth") && deviceEvidenceHtml.includes("leak"), "gateway queue depth and leak reported state must be visible from real twin fields");
  assert.ok(deviceEvidenceHtml.includes("replay yes"), "gateway recovery must use the explicit replayed envelope field");
  assert.ok(deviceEvidenceHtml.includes("INCIDENT-101-0001"), "normal incident correlation must remain visible");
  assert.equal(deviceEvidenceHtml.includes("NO-CORRELATION"), false, "supplied correlations must not be replaced with a missing marker");
  input("device", "mmWave");
  assert.equal(rowCount(elements.get("view").innerHTML), 1);
  input("device", "");
  assert.equal(rowCount(elements.get("view").innerHTML), 6);

  renderView("events");
  assert.equal(rowCount(elements.get("view").innerHTML), 2);
  input("event", "PMS");
  assert.equal(rowCount(elements.get("view").innerHTML), 1);
  input("event", "");
  assert.equal(rowCount(elements.get("view").innerHTML), 2);
  assert.equal(postCalls.length, 0, "local filters must not call POST endpoints");

  vm.runInContext(`state.selectedRoom = 101; state.busy = {
    "incident:101": true,
    ${JSON.stringify(`control:101:${hostileAttribute}`)}: true,
    "reservation:1001": true,
    "step:reset": true,
    "ai:query": true,
    "case:gateway_offline:recover": true
  };`, context);
  const busyRooms = renderView("rooms");
  assert.match(busyRooms, /data-incident="101" disabled aria-busy="true"/);
  assert.match(busyRooms, /data-control="cooling_on"[^>]*disabled aria-busy="true"/);
  assert.match(renderView("reservations"), /data-res-id="1001" disabled aria-busy="true"/);
  assert.match(renderView("overview"), /data-step="reset" disabled aria-busy="true"/);
  assert.match(renderView("ai"), /<button[^>]*disabled aria-busy="true">분석<\/button>/);
  assert.match(renderView("lab"), /data-case="gateway_offline" disabled aria-busy="true"/);
  vm.runInContext("state.busy = {};", context);

  vm.runInContext('state.data.dashboard.marker = "fresh"', context);
  delayNextDashboard = true;
  const staleRefresh = vm.runInContext("refreshAll()", context);
  await vm.runInContext('withMutation("race-proof", async () => true)', context);
  releaseDashboard();
  await staleRefresh;
  assert.equal(vm.runInContext("state.data.dashboard.marker", context), "fresh", "a stale auto-refresh must not overwrite state after a mutation starts");

  const firstCase = vm.runInContext('runCase("gateway_offline", "trigger")', context);
  const duplicateCase = vm.runInContext('runCase("gateway_offline", "trigger")', context);
  assert.equal(postCalls.filter((call) => call.path === "/api/demo/cases/gateway_offline/trigger").length, 1, "busy case action must ignore duplicate invocation");
  releaseCaseTrigger();
  await Promise.all([firstCase, duplicateCase]);
  assert.deepEqual(JSON.parse(postCalls.find((call) => call.path === "/api/demo/cases/gateway_offline/trigger").options.body), { role: "operator" }, "case trigger must send the selected role");

  vm.runInContext('state.role = "partner"; state.selectedRoom = 101;', context);
  const partnerOverview = renderView("overview");
  assert.equal((partnerOverview.match(/<button[^>]*data-step="[^"]+"[^>]*disabled/g) || []).length, 8, "partner presenter steps must all be visibly disabled");
  const partnerRooms = renderView("rooms");
  assert.match(partnerRooms, /data-control="cooling_on"[^>]*disabled/, "partner direct controls must be visibly disabled");
  assert.match(partnerRooms, /data-incident="101"[^>]*disabled/, "partner incident injection must be visibly disabled");
  const partnerReservations = renderView("reservations");
  assert.equal((partnerReservations.match(/<button[^>]*data-res-action="[^"]+"[^>]*disabled/g) || []).length, 3, "partner reservation actions must all be visibly disabled");
  const partnerLab = renderView("lab");
  assert.equal((partnerLab.match(/<button[^>]*data-case-operation="[^"]+"[^>]*disabled/g) || []).length, cases.length, "partner case actions must all be visibly disabled");

  const partnerPostsBefore = postCalls.length;
  const partnerToastsBefore = createdNodes.length;
  await vm.runInContext('runScenario("reset")', context);
  await vm.runInContext('submitReservationAction(1001, "confirm")', context);
  await vm.runInContext(`control(101, ${JSON.stringify(hostileAttribute)}, "cooling_on")`, context);
  await vm.runInContext('injectIncident(101)', context);
  await vm.runInContext('runCase("duplicate_booking", "trigger")', context);
  assert.equal(postCalls.length, partnerPostsBefore, "partner direct invocation must make zero POSTs across all mutation classes");
  assert.equal(createdNodes.length, partnerToastsBefore + 5, "each blocked partner mutation must expose feedback");
  for (const toast of createdNodes.slice(-5)) {
    assert.equal(toast.attributes.role, "alert", "partner read-only feedback must be accessible");
    assert.match(toast.innerHTML, /협력사|읽기 전용/);
  }

  vm.runInContext('state.role = "operator";', context);
  const doorPostsBefore = postCalls.length;
  const doorToastsBefore = createdNodes.length;
  await vm.runInContext('runScenario("door")', context);
  await vm.runInContext('submitReservationAction(1003, "door-code")', context);
  assert.equal(postCalls.length, doorPostsBefore, "operator must not POST either door access release path");
  assert.equal(createdNodes.length, doorToastsBefore + 2);
  for (const toast of createdNodes.slice(-2)) {
    assert.equal(toast.attributes.role, "alert", "administrator-required door feedback must be accessible");
    assert.match(toast.innerHTML, /관리자/);
  }

  vm.runInContext('state.role = "admin";', context);
  await vm.runInContext('runScenario("door")', context);
  await vm.runInContext('submitReservationAction(1003, "door-code")', context);
  assert.deepEqual(JSON.parse(postCalls.filter((call) => call.path === "/api/demo/step").at(-1).options.body), { step: "door", role: "admin" }, "admin presenter door step must send role");
  assert.deepEqual(JSON.parse(postCalls.filter((call) => call.path === "/api/reservations/1003/door-code").at(-1).options.body), { role: "admin" }, "admin reservation door action must send role");

  vm.runInContext('state.role = "operator";', context);
  const ordinaryStart = postCalls.length;
  await vm.runInContext('runScenario("reset")', context);
  await vm.runInContext('submitReservationAction(1001, "confirm")', context);
  await vm.runInContext('injectIncident(101)', context);
  await vm.runInContext('control(102, "102-light", "light_off")', context);
  await vm.runInContext('runCase("duplicate_booking", "trigger")', context);
  const ordinaryCalls = postCalls.slice(ordinaryStart);
  assert.equal(ordinaryCalls.length, 5);
  for (const call of ordinaryCalls) assert.equal(JSON.parse(call.options.body).role, "operator", `${call.path} must include the selected mutation role`);

  const waterPostsBefore = postCalls.filter((call) => call.path === "/api/demo/cases/water_leak/recover").length;
  for (const role of ["operator", "partner"]) {
    vm.runInContext(`state.role = ${JSON.stringify(role)};`, context);
    const toastCount = createdNodes.length;
    await vm.runInContext('runCase("water_leak", "recover")', context);
    assert.equal(postCalls.filter((call) => call.path === "/api/demo/cases/water_leak/recover").length, waterPostsBefore, `${role} must not POST water recovery`);
    assert.equal(vm.runInContext("state.pendingConfirm", context), null, `${role} must not receive an executable water modal`);
    assert.equal(elements.get("modal-root").innerHTML, "");
    assert.equal(createdNodes.length, toastCount + 1);
    assert.equal(createdNodes.at(-1).attributes.role, "alert", "water role error must be accessible");
    assert.match(createdNodes.at(-1).innerHTML, /관리자/);
    assert.match(createdNodes.at(-1).innerHTML, /전환/);
  }

  timers.length = 0;
  vm.runInContext('state.role = "admin";', context);
  await vm.runInContext('runCase("water_leak", "recover")', context);
  assert.notEqual(vm.runInContext("state.pendingConfirm", context), null, "admin must initially receive the water confirmation modal");
  const roleSelect = elements.get("role-select");
  roleSelect.value = "operator";
  roleSelect.listeners.change({ target: roleSelect });
  assert.equal(vm.runInContext("state.role", context), "operator");
  assert.equal(vm.runInContext("state.pendingConfirm", context), null, "role downgrade must invalidate the water confirmation");
  assert.equal(elements.get("modal-root").innerHTML, "", "role downgrade must close the water modal immediately");
  assert.equal(postCalls.filter((call) => call.path === "/api/demo/cases/water_leak/recover").length, waterPostsBefore, "role downgrade must not POST water recovery");

  timers.length = 0;
  const waterTrigger = element("water-recover-trigger");
  waterTrigger.dataset = { case: "water_leak", caseOperation: "recover" };
  const recoveredWaterAction = element("recovered-water-action");
  recoveredWaterAction.dataset = { case: "water_leak", caseOperation: "trigger" };
  recoveredWaterAction.disabled = true;
  const replacementWaterEvidence = element("replacement-water-related-screen");
  replacementWaterEvidence.dataset = { caseFocus: "water_leak", nav: "rooms" };
  focusTargets = [recoveredWaterAction, replacementWaterEvidence];
  document.activeElement = waterTrigger;
  vm.runInContext('state.role = "admin";', context);
  await vm.runInContext('runCase("water_leak", "recover")', context);
  assert.equal(postCalls.filter((call) => call.path === "/api/demo/cases/water_leak/recover").length, waterPostsBefore, "admin water recovery must wait for modal confirmation");
  runTimers();
  assert.equal(document.activeElement, modalCancel, "scheduled modal focus must reach the cancel button");
  const waterConfirm = vm.runInContext("confirmModal()", context);
  waterTrigger.isConnected = false;
  const duplicateWaterConfirm = vm.runInContext("confirmModal()", context);
  assert.match(elements.get("modal-root").innerHTML, /data-modal-confirm disabled aria-busy="true"/);
  await Promise.all([waterConfirm, duplicateWaterConfirm]);
  assert.equal(postCalls.filter((call) => call.path === "/api/demo/cases/water_leak/recover").length, waterPostsBefore + 1, "water modal must suppress duplicate confirmation");
  const waterCall = postCalls.filter((call) => call.path === "/api/demo/cases/water_leak/recover").at(-1);
  assert.deepEqual(JSON.parse(waterCall.options.body), { role: "admin", confirm_token: "CONFIRM" });
  assert.notEqual(document.activeElement, recoveredWaterAction, "disabled recovered action must never receive return focus");
  assert.equal(document.activeElement, replacementWaterEvidence, "water success must restore focus to the enabled related-screen control");

  const controlPostsBefore = postCalls.filter((call) => call.path === "/api/demo/step").length;
  vm.runInContext('state.data.dashboard.scenario = { step: "analyze", progress: 63, status: "in_progress" };', context);
  for (const role of ["operator", "partner"]) {
    vm.runInContext(`state.role = ${JSON.stringify(role)};`, context);
    const toastCount = createdNodes.length;
    await vm.runInContext('runScenario("control")', context);
    assert.equal(postCalls.filter((call) => call.path === "/api/demo/step").length, controlPostsBefore, `${role} must not POST presenter control`);
    assert.equal(vm.runInContext("state.pendingConfirm", context), null, `${role} must not receive an executable control modal`);
    assert.equal(createdNodes.length, toastCount + 1);
    assert.equal(createdNodes.at(-1).attributes.role, "alert", "presenter role error must be accessible");
    assert.match(createdNodes.at(-1).innerHTML, /관리자/);
    assert.match(createdNodes.at(-1).innerHTML, /전환/);
    assert.equal(vm.runInContext("state.data.dashboard.scenario.step", context), "analyze", "scenario must not advance for a non-admin");
  }

  timers.length = 0;
  const controlTrigger = element("presenter-control-trigger");
  controlTrigger.dataset = { step: "control" };
  const replacementControlTrigger = element("replacement-presenter-control-trigger");
  replacementControlTrigger.dataset = { step: "control" };
  focusTargets = [replacementControlTrigger];
  document.activeElement = controlTrigger;
  vm.runInContext('state.role = "admin";', context);
  await vm.runInContext('runScenario("control")', context);
  assert.equal(postCalls.filter((call) => call.path === "/api/demo/step").length, controlPostsBefore, "admin presenter control must wait for modal confirmation");
  assert.equal(vm.runInContext("state.data.dashboard.scenario.step", context), "analyze", "scenario must not advance before confirmation");
  runTimers();
  assert.equal(document.activeElement, modalCancel, "presenter control modal must receive scheduled focus");
  const controlConfirm = vm.runInContext("confirmModal()", context);
  controlTrigger.isConnected = false;
  const duplicateControlConfirm = vm.runInContext("confirmModal()", context);
  assert.match(elements.get("modal-root").innerHTML, /data-modal-confirm disabled aria-busy="true"/);
  await Promise.all([controlConfirm, duplicateControlConfirm]);
  const controlCalls = postCalls.filter((call) => call.path === "/api/demo/step");
  assert.equal(controlCalls.length, controlPostsBefore + 1, "presenter control modal must suppress duplicate confirmation");
  assert.deepEqual(JSON.parse(controlCalls.at(-1).options.body), { step: "control", role: "admin", confirm_token: "CONFIRM" });
  assert.equal(document.activeElement, replacementControlTrigger, "presenter success must restore focus to the newly rendered matching step control");

  renderView("ai");
  const draftInput = element("old-ai-query");
  draftInput.name = "query";
  draftInput.value = "배관 점검 & draft";
  draftInput.dataset = { focusIntent: "ai-query" };
  draftInput.matchers = ["[data-ai-query]"];
  draftInput.inView = true;
  const replacementDraftInput = element("replacement-ai-query");
  replacementDraftInput.name = "query";
  replacementDraftInput.dataset = { focusIntent: "ai-query" };
  replacementDraftInput.inView = true;
  document.activeElement = draftInput;
  focusTargets = [replacementDraftInput];
  documentListeners.input({ target: draftInput });
  await vm.runInContext("refreshAll()", context);
  assert.ok(elements.get("view").innerHTML.includes('value="배관 점검 &amp; draft"'), "auto-refresh must preserve the in-progress visible AI draft");
  assert.equal(document.activeElement, replacementDraftInput, "auto-refresh must restore the active in-view control by stable intent");
  const aiPostsBefore = postCalls.filter((call) => call.path === "/api/ai/query").length;
  const aiForm = element("ai-form");
  aiForm.matchers = ["[data-ai-form]"];
  aiForm.queryValue = "배관 점검 & draft";
  await documentListeners.submit({ target: aiForm, preventDefault() {} });
  assert.equal(postCalls.filter((call) => call.path === "/api/ai/query").length, aiPostsBefore + 1);
  assert.deepEqual(JSON.parse(postCalls.filter((call) => call.path === "/api/ai/query").at(-1).options.body), { query: "배관 점검 & draft" }, "AI submit must use the visible preserved draft");
  focusTargets = [];
  document.activeElement = returnFocus;

  vm.runInContext('showToast("오류", "상세", true)', context);
  assert.equal(createdNodes.at(-1).attributes.role, "alert", "error toast must expose alert semantics");

  document.activeElement = returnFocus;
  vm.runInContext('showModal("위험 조치", "확인", "관리자 승인", "실행", () => {})', context);
  const modalHtml = elements.get("modal-root").innerHTML;
  assert.match(modalHtml, /role="dialog"/);
  assert.match(modalHtml, /aria-modal="true"/);
  assert.match(modalHtml, /aria-labelledby="modal-title"/);
  assert.match(modalHtml, /data-modal-cancel/);
  assert.equal(elements.get("app-shell").inert, true, "opening a modal must make the application background inert");
  assert.equal(elements.get("app-shell").attributes["aria-hidden"], "true", "opening a modal must hide the application background from assistive technology");
  assert.equal(typeof documentListeners.keydown, "function");
  document.activeElement = modalConfirm;
  let preventedTab = false;
  documentListeners.keydown({ key: "Tab", shiftKey: false, preventDefault() { preventedTab = true; } });
  assert.equal(preventedTab, true);
  assert.equal(document.activeElement, modalCancel, "Tab on the final enabled dialog control must cycle to the first");
  document.activeElement = modalCancel;
  let preventedShiftTab = false;
  documentListeners.keydown({ key: "Tab", shiftKey: true, preventDefault() { preventedShiftTab = true; } });
  assert.equal(preventedShiftTab, true);
  assert.equal(document.activeElement, modalConfirm, "Shift+Tab on the first enabled dialog control must cycle to the last");
  documentListeners.keydown({ key: "Escape", preventDefault() {} });
  assert.equal(elements.get("modal-root").innerHTML, "", "Escape must close modal");
  assert.equal(document.activeElement, returnFocus, "closing modal must restore focus");
  assert.equal(elements.get("app-shell").inert, false, "closing a modal must restore the application background");
  assert.equal(elements.get("app-shell").attributes["aria-hidden"], undefined);

  const originalWaterStatus = vm.runInContext("state.data.energy.water_status", context);
  for (const waterStatus of ["normal", "cutoff"]) {
    vm.runInContext(`state.data.energy.water_status = ${JSON.stringify(waterStatus)}`, context);
    assert.ok(renderView("analytics").includes(waterStatus), `analytics must visibly render ${waterStatus}`);
  }
  vm.runInContext(`state.data.energy.water_status = ${JSON.stringify(originalWaterStatus)}`, context);

  const completeData = vm.runInContext("state.data", context);
  context.minimalData = {
    dashboard: { kpis: {}, rooms: [{}], alerts: [], integrations: [], scenario: {} }, rooms: [{}], reservations: [{}], events: [{}],
    integrations: [{}], energy: {}, pricing: {}, ai: {}, cases: [{}], operations: [{}], deviceLab: {},
  };
  vm.runInContext("state.data = minimalData; state.busy = {};", context);
  for (const key of Object.keys(expectedHeadings)) assert.doesNotThrow(() => renderView(key), `${key} must tolerate broadly missing optional metadata`);
  context.completeData = completeData;
  vm.runInContext("state.data = completeData;", context);

  console.log("Frontend runtime regression PASS · 9 views · 6 cases · 3 filters · race/busy/a11y/escaping/optional guards");
})().catch((error) => {
  console.error(error.stack || error);
  process.exitCode = 1;
});
