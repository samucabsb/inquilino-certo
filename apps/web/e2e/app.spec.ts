import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

function makeSyntheticJpegWithExif(): Buffer {
  const exif = Buffer.from("Exif\x00\x00synthetic-gps-metadata-1234", "binary");
  const segLen = Buffer.alloc(2);
  segLen.writeUInt16BE(exif.length + 2, 0);
  const sos = Buffer.from([
    0xff, 0xda, 0x00, 0x08, 0x01, 0x01, 0x00, 0x00, 0x3f, 0x00, 0xaa, 0xbb, 0xff, 0xd9,
  ]);
  return Buffer.concat([Buffer.from([0xff, 0xd8, 0xff, 0xe1]), segLen, exif, sos]);
}

function makeWebpChunk(id: string, payload: Buffer): Buffer {
  const header = Buffer.alloc(8);
  header.write(id, 0, 4, "ascii");
  header.writeUInt32LE(payload.length, 4);
  const pad = payload.length % 2 === 1 ? Buffer.from([0x00]) : Buffer.alloc(0);
  return Buffer.concat([header, payload, pad]);
}

function makeSyntheticWebpWithExif(): Buffer {
  const vp8x = makeWebpChunk("VP8X", Buffer.concat([Buffer.from([0x08]), Buffer.alloc(9)]));
  const exif = makeWebpChunk("EXIF", Buffer.from("Exif\x00\x00webp-meta", "binary"));
  const vp8 = makeWebpChunk("VP8 ", Buffer.from([0x00, 0x01, 0x02, 0x03]));
  const body = Buffer.concat([vp8x, exif, vp8]);
  const riffSize = Buffer.alloc(4);
  riffSize.writeUInt32LE(4 + body.length, 0);
  return Buffer.concat([Buffer.from("RIFF", "ascii"), riffSize, Buffer.from("WEBP", "ascii"), body]);
}

function uniqueEmail(tag: string, project: string): string {
  return `e2e-${project}-${tag}-${Date.now()}-${Math.floor(Math.random() * 10000)}@exemplo.com`;
}

test("tema claro: renderiza e passa WCAG 2.2 AA", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Inquilino Certo" })).toBeVisible();

  const a11yLight = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag22aa"])
    .analyze();
  const lightSerious = a11yLight.violations.filter(
    (v) => v.impact === "critical" || v.impact === "serious",
  );
  expect(lightSerious, JSON.stringify(lightSerious, null, 2)).toEqual([]);
});

test("tema escuro: alterna e passa WCAG 2.2 AA", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Inquilino Certo" })).toBeVisible();

  await page.getByRole("button", { name: /ativar tema escuro/i }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await page.evaluate(async () => {
    await Promise.allSettled(document.getAnimations().map((a) => a.finished));
  });

  const a11yDark = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag22aa"])
    .analyze();
  const darkSerious = a11yDark.violations.filter(
    (v) => v.impact === "critical" || v.impact === "serious",
  );
  expect(darkSerious, JSON.stringify(darkSerious, null, 2)).toEqual([]);
});

test("fluxo de erro acionável, sucesso e troca de abas sem overflow", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Inquilino Certo" })).toBeVisible();

  await page.getByLabel(/aluguel atual/i).fill("invalido");
  await page.getByRole("button", { name: /conferir reajuste/i }).click();
  await expect(page.getByRole("alert")).toBeVisible();

  await page.getByLabel(/aluguel atual/i).fill("2500,00");
  await page.getByRole("button", { name: /conferir reajuste/i }).click();
  await expect(page.getByRole("region", { name: /resultado: cálculo informativo/i })).toBeVisible();

  for (const [tabName, heading] of [
    [/vistoria/i, /vistoria inteligente/i],
    [/auditar contrato/i, /auditar contrato/i],
    [/histórico/i, /histórico recente/i],
  ] as const) {
    const tab = page.getByRole("tab", { name: tabName });
    await tab.scrollIntoViewIfNeeded();
    await tab.click();
    await expect(page.getByRole("heading", { name: heading })).toBeVisible();
  }

  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth > document.documentElement.clientWidth,
  );
  expect(overflow).toBe(false);
});

test("auth + auditoria HITL multiagente com minuta + exclusão LGPD", async ({
  page,
}, testInfo) => {
  const email = uniqueEmail("audit", testInfo.project.name);
  await page.goto("/");
  await page.getByRole("button", { name: /entrar \/ criar conta/i }).click();
  await page.getByRole("button", { name: /quero criar conta/i }).click();
  await page.getByLabel(/e-mail/i).fill(email);
  await page.getByLabel(/senha/i).fill("SenhaForte123!");
  await page.locator("form.auth-form button[type='submit']").click();
  await expect(page.getByText(email)).toBeVisible();

  await page.getByRole("tab", { name: /auditar contrato/i }).click();
  await page
    .getByLabel(/cole o texto/i)
    .fill(
      "Aluguel de R$ 2.500,00 pelo IPCA, prazo de 30 meses. CPF 123.456.789-00. Exige-se caução de 5 aluguéis.",
    );
  await page.getByRole("button", { name: /extrair campos/i }).click();
  await expect(page.getByText(/confirmação humana/i)).toBeVisible();

  await page.getByLabel(/confirmo que revisei/i).check();
  await page.getByRole("button", { name: /confirmar e auditar/i }).click();
  await expect(page.getByRole("region", { name: /resultado: diverge/i })).toBeVisible();
  await page.getByText(/trilha de execução multiagente/i).click();
  await expect(page.getByText(/pesquisador_legal/i)).toBeVisible();
  await expect(page.getByText(/agente_financeiro/i)).toBeVisible();
  await expect(page.getByRole("button", { name: /copiar minuta/i })).toBeVisible();

  await page.evaluate(() => window.scrollTo(0, 0));
  const excluirAudit = page.getByRole("button", { name: /excluir conta/i });
  await excluirAudit.scrollIntoViewIfNeeded();
  await excluirAudit.click();
  await page.getByRole("button", { name: /confirmar exclusão/i }).click();
  await expect(page.getByText(/modo anônimo/i)).toBeVisible();
});

test("auth + vistoria JPEG/WebP + histórico paginado por cursor + LGPD", async ({
  page,
}, testInfo) => {
  const email = uniqueEmail("vis", testInfo.project.name);
  await page.goto("/");
  await page.getByRole("button", { name: /entrar \/ criar conta/i }).click();
  await page.getByRole("button", { name: /quero criar conta/i }).click();
  await page.getByLabel(/e-mail/i).fill(email);
  await page.getByLabel(/senha/i).fill("SenhaForte123!");
  await page.locator("form.auth-form button[type='submit']").click();
  await expect(page.getByText(email)).toBeVisible();

  await page.getByRole("tab", { name: /vistoria/i }).click();
  await page.getByLabel(/foto de entrada/i).setInputFiles({
    name: "entrada.jpg",
    mimeType: "image/jpeg",
    buffer: makeSyntheticJpegWithExif(),
  });
  await page.getByLabel(/foto de saída/i).setInputFiles({
    name: "saida.webp",
    mimeType: "image/webp",
    buffer: makeSyntheticWebpWithExif(),
  });
  await page.getByRole("button", { name: /comparar vistoria/i }).click();
  await expect(page.getByRole("button", { name: /copiar relatório/i })).toBeVisible();
  await expect(page.getByText(/exif\/gps removidos/i)).toBeVisible();

  // Semeia 5 cálculos extras para garantir > 5 registros e testar cursor.
  for (let i = 0; i < 5; i += 1) {
    const seeded = await page.request.post("/api/v1/calculos/reajuste", {
      data: {
        aluguel_atual_cents: 200000 + i * 10000,
        indice: "IPCA",
        competencia_inicio: "2025-01",
        competencia_fim: "2025-12",
      },
    });
    expect(seeded.status()).toBe(200);
  }

  const histTab = page.getByRole("tab", { name: /histórico/i });
  await histTab.scrollIntoViewIfNeeded();
  await histTab.click();
  await expect(page.getByRole("button", { name: /carregar mais/i })).toBeVisible();
  const initialCount = await page.locator(".history-item").count();
  await page.getByRole("button", { name: /carregar mais/i }).click();
  await expect
    .poll(async () => page.locator(".history-item").count())
    .toBeGreaterThan(initialCount);

  await page.evaluate(() => window.scrollTo(0, 0));
  const excluirVis = page.getByRole("button", { name: /excluir conta/i });
  await excluirVis.scrollIntoViewIfNeeded();
  await excluirVis.click();
  await page.getByRole("button", { name: /confirmar exclusão/i }).click();
  await expect(page.getByText(/modo anônimo/i)).toBeVisible();
});
