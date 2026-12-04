import { expect, test } from "@playwright/test";

test.use({ baseURL: process.env.TEST_BASE_URL || "http://127.0.0.1:8380", viewport: { width: 1440, height: 900 } });

async function openPointReport(page: import("@playwright/test").Page, load = true) {
  if (load) await page.goto("/");
  const map = page.locator(".map[data-map-ready=true]");
  await map.waitFor();
  const box = (await map.boundingBox())!;
  await map.click({ position: { x: Math.round(box.width * 0.5), y: Math.round(box.height * 0.5) } });
  await expect(page.locator(".report.open")).toBeVisible();
  await page.getByRole("button", { name: "Report tools" }).click();
  await expect(page.locator(".report .eo-request")).toBeVisible();
}

test("latest request records AOI and toast expires", async ({ page }) => {
  await openPointReport(page);
  await expect(page.locator(".prov-meter, .report .quality")).toHaveCount(0);
  await expect(page.getByText("Demo request only", { exact: false })).toHaveCount(0);
  await page.getByRole("button", { name: "Request satellite data" }).click();
  await expect(page.getByRole("dialog", { name: "Request satellite data" })).toBeVisible();
  await page.getByRole("button", { name: "Submit request" }).click();
  await expect(page.getByRole("status")).toContainText("Next-pass imagery pending provider integration");
  await expect(page.getByRole("status")).toBeHidden({ timeout: 8_000 });
});

test("archive request requires valid dates and records selection", async ({ page }) => {
  await openPointReport(page);
  await page.getByRole("button", { name: "Request satellite data" }).click();
  await page.getByRole("radio", { name: "Archive" }).check();
  await expect(page.getByRole("checkbox", { name: "Mid res (10–20 m)" })).toBeChecked();
  await expect(page.getByRole("checkbox", { name: "High res (1–5 m)" })).toBeChecked();
  await expect(page.getByText("Sentinel-2", { exact: false })).toHaveCount(0);
  await page.getByLabel("Start date").fill("2026-10-20");
  await page.getByLabel("End date").fill("2026-10-10");
  await page.getByRole("button", { name: "Submit request" }).click();
  await expect(page.getByRole("alert")).toContainText("Start date");
  await page.getByLabel("End date").fill("2026-10-25");
  await page.getByRole("button", { name: "Submit request" }).click();
  await expect(page.getByRole("status")).toContainText("Archive request recorded");
});

test("saved report can be reopened with its timestamp and provenance", async ({ page }) => {
  await openPointReport(page);
  await page.getByRole("button", { name: "Save report snapshot" }).click();
  await expect(page.getByRole("status")).toContainText("Report snapshot saved");
  await page.reload();
  await openPointReport(page, false);
  await page.getByRole("button", { name: "Saved reports" }).click();
  await page.getByRole("button", { name: /Open saved report/ }).first().click();
  await expect(page.getByRole("dialog", { name: "Saved report" })).toContainText("Data version");
  await expect(page.getByRole("dialog", { name: "Saved report" })).toContainText("Overall risk");
  await page.getByRole("dialog", { name: "Saved report" }).locator("summary", { hasText: "Flood & water" }).click();
  await expect(page.getByRole("dialog", { name: "Saved report" }).getByText("Flood susceptibility")).toBeVisible();
});

test("forecast outage leaves report usable", async ({ page }) => {
  await page.route("**/api/v1/weather?*", (route) => route.fulfill({ status: 503, contentType: "application/json", body: '{"detail":"Forecast unavailable"}' }));
  await openPointReport(page);
  await expect(page.getByText("Forecast unavailable")).toBeVisible();
  await page.getByRole("button", { name: "Evidence", exact: true }).click();
  await expect(page.getByText("Parameter evidence")).toBeVisible();
});

test("dashboard hides provenance count summary", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "City dashboard" }).click();
  await expect(page.locator(".dash")).toBeVisible();
  await expect(page.locator(".dash-hero p.muted")).toContainText("369 wards");
  await expect(page.locator(".hero-prov")).toHaveCount(0);
});

test("high forecast cloud cover warns inside request dialog", async ({ page }) => {
  await page.route("**/api/v1/weather?*", (route) => route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({
    fetched_at: "2026-10-29T10:00:00Z", rain_next_24h_mm: 4, peak_gust_next_72h_kmh: 20,
    thunderstorm_next_72h: false, cloud_cover_next_24h_pct: 85, source: "Open-Meteo",
  }) }));
  await openPointReport(page);
  await page.getByRole("button", { name: "Request satellite data" }).click();
  await expect(page.getByRole("dialog", { name: "Request satellite data" })).toContainText("85% forecast cloud cover");
  await expect(page.getByRole("dialog", { name: "Request satellite data" })).toContainText("imagery may be obscured");
  await page.getByRole("radio", { name: "Archive" }).check();
  await expect(page.getByRole("dialog", { name: "Request satellite data" })).not.toContainText("imagery may be obscured");
});

test("retry after lost response reuses satellite request key", async ({ page }) => {
  const keys: string[] = [];
  await page.route("**/api/v1/satellite-requests", async (route) => {
    keys.push(route.request().postDataJSON().request_key);
    if (keys.length === 1) {
      await route.fetch();
      await route.fulfill({ status: 503, contentType: "application/json", body: '{"detail":"Response lost"}' });
    } else await route.continue();
  });
  await openPointReport(page);
  await page.getByRole("button", { name: "Request satellite data" }).click();
  await page.getByRole("button", { name: "Submit request" }).click();
  await expect(page.getByRole("alert")).toContainText("Response lost");
  await page.getByRole("button", { name: "Submit request" }).click();
  await expect(page.getByRole("status")).toContainText("Request recorded");
  expect(keys).toHaveLength(2);
  expect(keys[1]).toBe(keys[0]);
});

test("Escape closes request dialog without clearing AOI", async ({ page }) => {
  await openPointReport(page);
  await page.getByRole("button", { name: "Request satellite data" }).click();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog", { name: "Request satellite data" })).toBeHidden();
  await expect(page.locator(".report.open")).toBeVisible();
});
