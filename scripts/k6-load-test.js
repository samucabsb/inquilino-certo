// Teste de carga proporcional e degradação graciosa — Inquilino Certo v1.2.0.
// Exemplos:
//   k6 run -e BASE_URL=http://127.0.0.1:8000 -e PROFILE=smoke scripts/k6-load-test.js
//   k6 run -e BASE_URL=http://127.0.0.1:8000 -e PROFILE=load scripts/k6-load-test.js
//   k6 run -e BASE_URL=http://127.0.0.1:8000 -e PROFILE=spike scripts/k6-load-test.js
//   k6 run -e BASE_URL=http://127.0.0.1:8000 -e PROFILE=degraded_off scripts/k6-load-test.js
//   k6 run -e BASE_URL=http://127.0.0.1:8000 -e PROFILE=degraded_slow scripts/k6-load-test.js

import http from "k6/http";
import { check, sleep } from "k6";

const BASE_URL = __ENV.BASE_URL || "http://127.0.0.1:8000";
const ENDPOINT = __ENV.ENDPOINT || "";
const PROFILE = __ENV.PROFILE || "smoke";

const HYBRID_QUERIES = [
  "multa+rescisao",
  "caucao+3+meses",
  "fiador+garantia",
  "reajuste+aluguel+ipca",
  "condominio+inadimplente",
  "despesas+extraordinarias+locador",
  "direito+preferencia+venda",
  "art+4+transferencia+emprego",
];

const profiles = {
  smoke: {
    stages: [{ duration: "20s", target: 10 }],
    thresholds: {
      http_req_failed: ["rate<0.01"],
      http_req_duration: ["p(95)<150", "p(99)<400"],
    },
  },
  load: {
    stages: [
      { duration: "15s", target: 25 },
      { duration: "45s", target: 50 },
      { duration: "10s", target: 0 },
    ],
    thresholds: {
      http_req_failed: ["rate<0.01"],
      http_req_duration: ["p(95)<150", "p(99)<400"],
    },
  },
  spike: {
    stages: [
      { duration: "10s", target: 15 },
      { duration: "20s", target: 100 },
      { duration: "10s", target: 15 },
      { duration: "10s", target: 0 },
    ],
    thresholds: {
      http_req_failed: ["rate<0.01"],
      http_req_duration: ["p(95)<250", "p(99)<600"],
    },
  },
  degraded_off: {
    stages: [{ duration: "15s", target: 10 }],
    thresholds: {
      http_req_failed: ["rate==0"],
      checks: ["rate==1"],
    },
  },
  degraded_slow: {
    stages: [{ duration: "15s", target: 5 }],
    thresholds: {
      http_req_failed: ["rate==0"],
      checks: ["rate==1"],
    },
  },
};

const selected = profiles[PROFILE] || profiles.smoke;
export const options = {
  stages: selected.stages,
  thresholds: selected.thresholds,
};

http.setResponseCallback(
  PROFILE === "spike"
    ? http.expectedStatuses(200, 429)
    : http.expectedStatuses(200),
);

const AUDIT_PAYLOAD = JSON.stringify({
  confirmado_pelo_usuario: true,
  aluguel_cents: 250000,
  indice: "IPCA",
  multa_base_alugueis: "6",
  prazo_meses: 30,
  clausulas_texto: "Exige-se caução de 5 aluguéis e fiador solidário.",
});

export default function () {
  if (PROFILE === "degraded_off" || PROFILE === "degraded_slow") {
    const res = http.post(`${BASE_URL}/api/v1/contratos/auditar`, AUDIT_PAYLOAD, {
      headers: { "Content-Type": "application/json" },
      timeout: "5s",
    });
    let body = {};
    try {
      body = res.json();
    } catch {
      body = {};
    }
    check(res, {
      "status 200": (r) => r.status === 200,
      "fallback determinístico ativo": () => body.provider_usado === "deterministic_fallback",
      "veredito Diverge preservado": () => body.veredito === "Diverge",
    });
    sleep(0.2);
    return;
  }

  const targetPath =
    ENDPOINT ||
    `/api/v1/rag/buscar?q=${HYBRID_QUERIES[(__VU + __ITER) % HYBRID_QUERIES.length]}&mode=hybrid`;
  const res = http.get(`${BASE_URL}${targetPath}`, { timeout: "5s" });
  check(res, {
    "status 200 (ou 429 em spike)": (r) =>
      r.status === 200 || (PROFILE === "spike" && r.status === 429),
  });
  sleep(0.2);
}
