import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

import { mockApi, textFile } from "./mockApi";

test("upload, ask and see sources", async ({ page }) => {
  const state = await mockApi(page);
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();

  await page.locator('input[type="file"]').first().setInputFiles(textFile("policy.txt"));
  await expect(page.getByText("policy.txt")).toBeVisible();

  await page.getByRole("textbox").fill("Is water damage covered?");
  await page.keyboard.press("Enter");
  await expect(page.getByText(/The policy covers water damage/)).toBeVisible();

  // Every request carried the same session ID.
  expect(state.sessionIds.size).toBe(1);
  expect([...state.sessionIds][0]).toMatch(/^[0-9a-f-]{36}$/);
});

test("documents accumulate and can be cleared", async ({ page }) => {
  await mockApi(page);
  await page.goto("/");
  await page.locator('input[type="file"]').first().setInputFiles(textFile("a.txt"));
  await expect(page.getByText("a.txt")).toBeVisible();

  await page.getByRole("button", { name: "+ Add document" }).waitFor();
  await page.locator('input[type="file"]').first().setInputFiles(textFile("b.txt"));
  await expect(page.getByRole("listitem")).toHaveCount(2);

  await page.getByRole("button", { name: "Clear all" }).click();
  await expect(page.getByRole("button", { name: /Upload a PDF, DOCX or TXT document/ })).toBeVisible();
});

test("API errors are shown, not swallowed", async ({ page }) => {
  await mockApi(page, { apiKeyConfigured: false, askStatus: 503 });
  await page.goto("/");
  await expect(page.getByRole("status")).toContainText("no Groq API key");

  await page.locator('input[type="file"]').first().setInputFiles(textFile("policy.txt"));
  await page.getByRole("textbox").fill("Anything?");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("alert").filter({ hasText: "GROQ_API_KEY" })).toBeVisible();
});

test("upload zone works from the keyboard", async ({ page }) => {
  await mockApi(page);
  await page.goto("/");
  const zone = page.getByRole("button", { name: /Upload a PDF, DOCX or TXT document/ });
  await zone.focus();
  const chooser = page.waitForEvent("filechooser");
  await page.keyboard.press("Enter");
  await (await chooser).setFiles(textFile("keyboard.txt"));
  await expect(page.getByText("keyboard.txt")).toBeVisible();
});

for (const width of [375, 768, 1440]) {
  test(`no horizontal scroll at ${width}px`, async ({ page }) => {
    await mockApi(page);
    await page.setViewportSize({ width, height: 900 });
    await page.goto("/");
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(overflow).toBeLessThanOrEqual(0);
  });
}

test("no WCAG A/AA violations (upload and chat views)", async ({ page }) => {
  await mockApi(page);
  await page.goto("/");
  await page.waitForTimeout(1500); // let entrance animations finish
  const scan = () => new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze();
  expect((await scan()).violations).toEqual([]);

  await page.locator('input[type="file"]').first().setInputFiles(textFile("policy.txt"));
  await page.getByRole("textbox").fill("Is water damage covered?");
  await page.keyboard.press("Enter");
  await expect(page.getByText(/The policy covers water damage/)).toBeVisible();
  await page.waitForTimeout(1500);
  expect((await scan()).violations).toEqual([]);
});
