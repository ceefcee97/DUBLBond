import { expect, test } from "@playwright/test";
import { origin } from "../playwright.gui.config";

const drawing = Buffer.from(
  '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 50" width="100" height="50"><path d="M10 38 35 12 60 38 90 12" fill="none" stroke="black" stroke-width="2"/></svg>',
);

test("prepares, generates, inspects, exports and reopens a drawing offline", async ({
  page,
  context,
}, testInfo) => {
  const external: string[] = [];
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await context.route("**/*", (route) => {
    const url = new URL(route.request().url());
    if (url.origin === origin) return route.continue();
    external.push(url.href);
    return route.abort();
  });

  await page.goto("/");
  await page.keyboard.press("Tab");
  await expect(
    page.getByRole("link", { name: "Skip to workspace" }),
  ).toBeFocused();
  await page.getByLabel("Drawing file").setInputFiles({
    name: "zig-zag.svg",
    mimeType: "image/svg+xml",
    buffer: drawing,
  });
  await expect(
    page.getByRole("img", { name: "Prepared drawing" }),
  ).toBeVisible();
  await page
    .getByRole("combobox", { name: "Mode", exact: true })
    .selectOption("outline");
  await page
    .getByRole("combobox", { name: "Effort", exact: true })
    .selectOption("quick");
  await page.getByLabel("Candidates", { exact: true }).fill("3");
  await page.getByLabel("Seed", { exact: true }).fill("18446744073709551615");
  await page.getByRole("button", { name: "Generate candidates" }).click();
  await expect(page.getByText(/Generation (completed|partial)/)).toBeVisible({
    timeout: 45_000,
  });
  await expect(
    page.getByRole("combobox", { name: "Project history" }),
  ).toContainText("18446744073709551615");
  const artwork = page.getByRole("img", { name: "Molecular artwork" });
  const smiles = page.getByTestId("candidate-smiles");
  await expect(artwork).toBeVisible();
  await expect
    .poll(() =>
      page
        .getByLabel("Scrollable molecule artwork")
        .evaluate((node) => node.scrollHeight <= node.clientHeight + 1),
    )
    .toBe(true);
  await expect(smiles).not.toBeEmpty();
  const identity = await smiles.innerText();
  const skeletal = await artwork.getAttribute("src");
  await page
    .getByRole("combobox", { name: "Hydrogens", exact: true })
    .selectOption("expanded");
  await expect(artwork).not.toHaveAttribute("src", skeletal ?? "");
  await expect(smiles).toHaveText(identity);
  await page.getByRole("button", { name: "Save view settings" }).click();
  await expect(
    page.getByText("View settings saved to the project."),
  ).toBeVisible();
  await page
    .getByRole("combobox", { name: "Layout", exact: true })
    .selectOption("conventional");
  await expect(smiles).toHaveText(identity);
  await page
    .getByRole("combobox", { name: "Aromatic bonds", exact: true })
    .selectOption("circle");
  await expect(smiles).toHaveText(identity);
  await page
    .getByRole("combobox", { name: "View", exact: true })
    .selectOption("overlay");
  await expect(page.getByRole("img", { name: "Source overlay" })).toBeVisible();

  const favorite = page.getByRole("button", { name: /^Favorite / }).first();
  await favorite.click();
  await expect(favorite).toHaveAttribute("aria-pressed", "true");
  await page
    .getByRole("combobox", { name: "Format", exact: true })
    .selectOption("sdf");
  const [molecule] = await Promise.all([
    page.waitForEvent("download"),
    page.getByRole("button", { name: "Download candidate" }).click(),
  ]);
  expect(molecule.suggestedFilename()).toMatch(/\.sdf$/);
  const [bundle] = await Promise.all([
    page.waitForEvent("download"),
    page.getByRole("button", { name: "Export all candidates" }).click(),
  ]);
  expect(bundle.suggestedFilename()).toBe("dublbond-candidates.zip");
  const [project] = await Promise.all([
    page.waitForEvent("download"),
    page.getByRole("button", { name: "Save project" }).click(),
  ]);
  const file = testInfo.outputPath("drawing.dublbond");
  await project.saveAs(file);
  await page.getByLabel("Project file").setInputFiles(file);
  await expect(smiles).toHaveText(identity);
  await expect(
    page.getByRole("combobox", { name: "Hydrogens", exact: true }),
  ).toHaveValue("expanded");
  await expect(favorite).toHaveAttribute("aria-pressed", "true");
  await page.screenshot({
    path: testInfo.outputPath("candidate-workspace.png"),
    fullPage: true,
  });
  await page
    .getByRole("button", { name: "Open butterfly reference project" })
    .click();
  await expect(
    page.getByText(/butterfly/i).and(page.locator(".filename")),
  ).toBeVisible();
  expect(external).toEqual([]);
  expect(errors).toEqual([]);
});

test("requires the local host, matching session and same origin", async ({
  page,
  request,
}) => {
  await page.goto("/");
  const token = await page
    .locator('meta[name="dublbond-session"]')
    .getAttribute("content");
  expect(token).toBeTruthy();
  const wrongHost = await request.get("/api/v1/health", {
    headers: { Host: "invalid.example" },
  });
  expect(wrongHost.status()).toBe(400);
  const missing = await request.get("/api/v1/palettes");
  expect(missing.status()).toBe(403);
  const crossOrigin = await request.post("/api/v1/projects", {
    headers: {
      Origin: "http://invalid.example",
      "X-Dublbond-Session": token ?? "",
    },
    data: {},
  });
  expect(crossOrigin.status()).toBe(403);
  const correct = await request.get("/api/v1/palettes", {
    headers: { "X-Dublbond-Session": token ?? "" },
  });
  expect(correct.ok()).toBeTruthy();
  expect(correct.headers()["content-security-policy"]).toContain(
    "connect-src 'self'",
  );
});

test("reports work, allows one generation job and recovers from cancellation", async ({
  page,
  request,
}) => {
  await page.goto("/");
  const token = await page
    .locator('meta[name="dublbond-session"]')
    .getAttribute("content");
  const headers = { Origin: origin, "X-Dublbond-Session": token ?? "" };
  const first = await request.post("/api/v1/projects", { headers, data: {} });
  const id = ((await first.json()) as { id: string }).id;
  const path = "/api/v1/projects/" + id;
  expect(
    (await request.post(path + "/source", { headers, data: drawing })).ok(),
  ).toBeTruthy();
  const config = { optimization: { effort: "thorough" } };
  const started = await request.post(path + "/generate", {
    headers,
    data: config,
  });
  expect(started.ok()).toBeTruthy();
  const job = ((await started.json()) as { id: string }).id;
  expect(
    (
      await request.post(path + "/generate", { headers, data: config })
    ).status(),
  ).toBe(409);
  const jobPath = "/api/v1/jobs/" + job;
  await expect
    .poll(
      async () => {
        const result = await request.get(jobPath, { headers });
        return (
          ((await result.json()) as { progress: { evaluations?: number } })
            .progress.evaluations ?? -1
        );
      },
      { timeout: 20_000 },
    )
    .toBeGreaterThanOrEqual(0);
  expect(
    (await request.post(jobPath + "/cancel", { headers })).ok(),
  ).toBeTruthy();
  await expect
    .poll(
      async () => {
        const result = await request.get(jobPath, { headers });
        return ((await result.json()) as { status: string }).status;
      },
      { timeout: 20_000 },
    )
    .toMatch(/^(partial|cancelled)$/);
  const retried = await request.post(path + "/generate", {
    headers,
    data: {
      generation: { mode: "outline" },
      optimization: { effort: "quick" },
    },
  });
  expect(retried.ok()).toBeTruthy();
  const next = ((await retried.json()) as { id: string }).id;
  await expect
    .poll(
      async () => {
        const result = await request.get("/api/v1/jobs/" + next, { headers });
        return ((await result.json()) as { valid_candidates: number })
          .valid_candidates;
      },
      { timeout: 30_000 },
    )
    .toBeGreaterThan(0);
});
