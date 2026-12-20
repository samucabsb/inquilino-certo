import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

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

  // Fluxo de erro acionável (aluguel inválido)
  await page.getByLabel(/aluguel atual/i).fill("invalido");
  await page.getByRole("button", { name: /conferir reajuste/i }).click();
  await expect(page.getByRole("alert")).toBeVisible();

  // Fluxo de sucesso
  await page.getByLabel(/aluguel atual/i).fill("2500,00");
  await page.getByRole("button", { name: /conferir reajuste/i }).click();
  await expect(page.getByRole("region", { name: /resultado: confere/i })).toBeVisible();

  // Navegação pelas abas principais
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
