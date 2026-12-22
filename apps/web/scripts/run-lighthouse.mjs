import { spawnSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { chromium } from "@playwright/test";

const BASE_URL = process.env.BASE_URL || "http://localhost:8000";
const CHROME_PATH = process.env.CHROME_PATH || chromium.executablePath();
const LHCI_BIN = path.resolve(
  "node_modules",
  ".bin",
  process.platform === "win32" ? "lhci.cmd" : "lhci",
);

function runLhci(configPath, label) {
  console.log(`\n=== Lighthouse CI: ${label} ===`);
  const res = spawnSync(LHCI_BIN, ["autorun", `--config=${configPath}`], {
    stdio: "inherit",
    shell: process.platform === "win32",
    env: { ...process.env, CHROME_PATH },
  });
  if (res.status !== 0) {
    process.exit(res.status ?? 1);
  }
}

async function seedSyntheticAccount() {
  const email = `lhci-${Date.now()}@exemplo.com`;
  const reg = await fetch(`${BASE_URL}/api/v1/auth/register`, {
    method: "POST",
    headers: { "Content-Type": "application/json", Connection: "close" },
    body: JSON.stringify({ email, password: "SenhaForte123!" }),
  });
  if (!reg.ok) {
    throw new Error(`Falha ao criar conta sintética LHCI: HTTP ${reg.status}`);
  }
  const setCookie = reg.headers.get("set-cookie") || "";
  const match = setCookie.match(/ic_session=([^;]+)/);
  if (!match) {
    throw new Error("Cookie ic_session não retornado no registro.");
  }
  const cookieHeader = `ic_session=${match[1]}`;
  const headers = {
    "Content-Type": "application/json",
    Cookie: cookieHeader,
    Connection: "close",
  };

  await fetch(`${BASE_URL}/api/v1/calculos/reajuste`, {
    method: "POST",
    headers,
    body: JSON.stringify({
      aluguel_atual_cents: 250000,
      indice: "IPCA",
      competencia_inicio: "2025-01",
      competencia_fim: "2025-12",
    }),
  });
  await fetch(`${BASE_URL}/api/v1/calculos/multa-rescisao`, {
    method: "POST",
    headers,
    body: JSON.stringify({
      aluguel_cents: 250000,
      multa_base_alugueis: "3",
      data_inicio_contrato: "2025-01-01",
      data_fim_contrato: "2027-07-01",
      data_saida: "2026-01-01",
      isencao_transferencia_emprego: false,
    }),
  });
  return cookieHeader;
}

async function deleteSyntheticAccount(cookieHeader) {
  for (let attempt = 0; attempt < 2; attempt += 1) {
    try {
      await fetch(`${BASE_URL}/api/v1/auth/me`, {
        method: "DELETE",
        headers: { Cookie: cookieHeader, Connection: "close" },
      });
      return;
    } catch (err) {
      if (attempt === 1) throw err;
    }
  }
}

async function main() {
  const baseCfg = JSON.parse(fs.readFileSync("lighthouserc.json", "utf8"));
  const pubCfg = structuredClone(baseCfg);
  pubCfg.ci.collect.url = [`${BASE_URL}/`];
  const pubPath = path.resolve(".lighthouseci-public.tmp.json");
  const authPath = path.resolve(".lighthouseci-auth.tmp.json");
  fs.mkdirSync(".lighthouseci", { recursive: true });
  fs.writeFileSync(pubPath, JSON.stringify(pubCfg, null, 2));

  let cookieHeader = "";
  try {
    runLhci(pubPath, "Public View");
    cookieHeader = await seedSyntheticAccount();
    const authCfg = structuredClone(baseCfg);
    authCfg.ci.collect.url = [`${BASE_URL}/`];
    authCfg.ci.collect.settings.extraHeaders = { Cookie: cookieHeader };
    authCfg.ci.upload.outputDir = ".lighthouseci/auth";
    fs.writeFileSync(authPath, JSON.stringify(authCfg, null, 2));
    runLhci(authPath, "Authenticated View (synthetic data)");
  } finally {
    if (cookieHeader) {
      await deleteSyntheticAccount(cookieHeader);
    }
    fs.rmSync(pubPath, { force: true });
    fs.rmSync(authPath, { force: true });
  }
}

await main();
