// Load test of the API through the Next.js proxy, as the browser uses it (k6).
// Run with docs/deployment.md ("Load test"): the full stack with the demo dataset.
//
// Three seeded users sign in once (setup), then virtual users replay a read-heavy mix:
// lists, details, telemetry, document search (hybrid + rerank on CPU) and, rarely, an
// agent run (bounded per user by AGENT_RUNS_PER_MINUTE). Thresholds fail the run.
import http from "k6/http";
import { check, fail, sleep } from "k6";

const BASE = __ENV.BASE_URL || "http://frontend:3000";
const SEARCH_SHARE = Number(__ENV.SEARCH_SHARE ?? 0.25); // share of iterations that search
const AGENT_PER_MIN = Number(__ENV.AGENT_PER_MIN ?? 6);
const PASSWORD = __ENV.LOAD_USER_PASSWORD;
const USERS = [
  "taylor.kim@fieldops.example",
  "sam.rivera@fieldops.example",
  "alex.morgan@fieldops.example",
];
const TAGS = ["EQ-101", "EQ-104", "EQ-110", "EQ-123", "EQ-140"];
const QUERIES = [
  "logger stopped transmitting after firmware update",
  "how to replace the SD card",
  "solar panel cleaning procedure",
  "gateway reachable but no data forwarded",
];

export const options = {
  scenarios: {
    reads: {
      executor: "ramping-vus",
      startVUs: 1,
      stages: [
        { duration: "30s", target: 10 },
        { duration: "1m", target: 20 },
        { duration: "1m", target: 20 },
        { duration: "20s", target: 0 },
      ],
      exec: "reads",
    },
    agent: {
      executor: "constant-arrival-rate",
      rate: Math.max(AGENT_PER_MIN, 1), // per minute, all users: under the per-user limit
      timeUnit: "1m",
      duration: "2m30s",
      preAllocatedVUs: 3,
      exec: AGENT_PER_MIN > 0 ? "agentRun" : "idle",
    },
  },
  thresholds: {
    http_req_failed: ["rate<0.01"],
    "http_req_duration{kind:read}": ["p(95)<500"],
    "http_req_duration{kind:search}": ["p(95)<3000"],
    "http_req_duration{kind:agent}": ["p(95)<15000"],
    checks: ["rate>0.99"],
  },
  summaryTrendStats: ["avg", "med", "p(95)", "max"],
};

function cookieHeader(res) {
  return Object.entries(res.cookies)
    .map(([name, values]) => `${name}=${values[0].value}`)
    .join("; ");
}

export function setup() {
  if (!PASSWORD) fail("Set LOAD_USER_PASSWORD (the seeded users' password).");
  return USERS.map((email) => {
    const res = http.post(`${BASE}/api/v1/auth/login`, JSON.stringify({ email, password: PASSWORD }), {
      headers: { "Content-Type": "application/json", "X-Requested-With": "k6" },
    });
    if (res.status !== 200) fail(`login failed for ${email}: ${res.status}`);
    return cookieHeader(res);
  });
}

function params(cookie, kind, name, extra = {}) {
  return {
    headers: { Cookie: cookie, "X-Requested-With": "k6", ...extra },
    tags: { kind, name },
  };
}

const pick = (items) => items[Math.floor(Math.random() * items.length)];

export function reads(sessions) {
  const cookie = sessions[__VU % sessions.length];
  const tag = pick(TAGS);
  const responses = http.batch([
    ["GET", `${BASE}/api/v1/equipment?page_size=20`, null, params(cookie, "read", "equipment list")],
    ["GET", `${BASE}/api/v1/incidents?page_size=20`, null, params(cookie, "read", "incident list")],
    ["GET", `${BASE}/api/v1/equipment/${tag}`, null, params(cookie, "read", "equipment detail")],
    ["GET", `${BASE}/api/v1/equipment/${tag}/telemetry`, null, params(cookie, "read", "telemetry")],
    ["GET", `${BASE}/api/v1/interventions?page_size=20`, null, params(cookie, "read", "intervention list")],
  ]);
  check(responses, { "reads: all 200": (rs) => rs.every((r) => r.status === 200) });
  if (Math.random() < SEARCH_SHARE) {
    const res = http.post(
      `${BASE}/api/v1/search`,
      JSON.stringify({ query: pick(QUERIES), top_k: 5 }),
      params(cookie, "search", "search", { "Content-Type": "application/json" }),
    );
    check(res, { "search: 200": (r) => r.status === 200 });
  }
  sleep(1 + Math.random());
}

export function agentRun(sessions) {
  const cookie = sessions[__ITER % sessions.length];
  const json = { "Content-Type": "application/json" };
  const conv = http.post(
    `${BASE}/api/v1/conversations`,
    JSON.stringify({ title: "load test" }),
    params(cookie, "read", "conversation create", json),
  );
  if (!check(conv, { "conversation: 201": (r) => r.status === 201 })) return;
  const res = http.post(
    `${BASE}/api/v1/conversations/${conv.json("id")}/messages`,
    JSON.stringify({ content: `${pick(TAGS)} stopped sending data this morning` }),
    params(cookie, "agent", "agent run", { ...json, Accept: "text/event-stream" }),
  );
  check(res, {
    "agent: 200": (r) => r.status === 200,
    // A run ends, or pauses for an approval or a clarification; it never fails.
    "agent: run ended or paused": (r) =>
      /event: (run\.completed|approval\.required|clarification\.required)/.test(r.body || "") &&
      !/event: run\.failed/.test(r.body || ""),
  });
}

export function idle() {}
