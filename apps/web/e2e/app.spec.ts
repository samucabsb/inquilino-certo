import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

test("jornada de reajuste + acessibilidade WCAG 2.2 AA", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Inquilino Certo" })).toBeVisible();

  const a11y = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag22aa"])
    .analyze();
  const criticalOrSerious = a11y.violations.filter(
    (v) => v.impact === "critical" || v.impact === "serious",
  );
  expect(criticalOrSerious, JSON.stringify(criticalOrSerious, null, 2)).toEqual([]);

  await page.getByRole("button", { name: /conferir reajuste/i }).click();
  await expect(page.getByRole("region", { name: /resultado: confere/i })).toBeVisible();

  const vistoriaTab = page.getByRole("tab", { name: /vistoria/i });
  await vistoriaTab.scrollIntoViewIfNeeded();
  await vistoriaTab.click();
  await expect(page.getByRole("heading", { name: /vistoria inteligente/i })).toBeVisible();

  const auditTab = page.getByRole("tab", { name: /auditar contrato/i });
  await auditTab.scrollIntoViewIfNeeded();
  await auditTab.click();
  await expect(page.getByRole("heading", { name: /auditar contrato/i })).toBeVisible();

  // Sem overflow horizontal em desktop ou mobile
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth > document.documentElement.clientWidth,
  );
  expect(overflow).toBe(false);
});
