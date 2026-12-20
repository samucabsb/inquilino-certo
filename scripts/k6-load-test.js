// Teste de carga proporcional (T2–T4) — baseado em templates/k6-load-test.js.
// Fase 1 (T2): perfil smoke em endpoint determinístico.
//   k6 run -e BASE_URL=http://127.0.0.1:8000 -e PROFILE=smoke scripts/k6-load-test.js

import http from "k6/http";
import { check, sleep } from "k6";

const BASE_URL = __ENV.BASE_URL || "http://127.0.0.1:8000";
const ENDPOINT = __ENV.ENDPOINT || "/health/ready";
const PROFILE = __ENV.PROFILE || "smoke";

const profiles = {
  smoke: {
    stages: [{ duration: "30s", target: 10 }],
  },
  load: {
    stages: [
      { duration: "30s", target: 25 },
      { duration: "2m", target: 50 },
      { duration: "30s", target: 0 },
    ],
  },
  spike: {
    stages: [
      { duration: "20s", target: 15 },
      { duration: "30s", target: 120 },
      { duration: "30s", target: 15 },
      { duration: "20s", target: 0 },
    ],
  },
};

export const options = {
  ...(profiles[PROFILE] || profiles.smoke),
  thresholds: {
    http_req_failed: ["rate<0.01"],
    http_req_duration: ["p(95)<150", "p(99)<400"],
  },
};

http.setResponseCallback(
  PROFILE === "spike"
    ? http.expectedStatuses(200, 429)
    : http.expectedStatuses(200),
);

export default function () {
  const res = http.get(`${BASE_URL}${ENDPOINT}`, { timeout: "5s" });
  check(res, {
    "status 200 (ou 429 em spike)": (r) =>
      r.status === 200 || (PROFILE === "spike" && r.status === 429),
  });
  sleep(0.3);
}
