import { randomUUID } from "node:crypto";
import { expect, test } from "@playwright/test";
import { origin } from "../playwright.gui.config";

test("uses an attachment fragment created in the graphical editor", async ({
  page,
  request,
  context,
}) => {
  const external: string[] = [];
  await context.route("**/*", (route) => {
    const url = new URL(route.request().url());
    if (url.origin === origin) return route.continue();
    external.push(url.href);
    return route.abort();
  });
  await page.goto("/");
  await page
    .getByRole("button", { name: "Fragment editor", exact: true })
    .click();
  const load = page.getByRole("button", { name: "Load structure" });
  await page.getByLabel("SMILES or Molfile").fill("CO");
  await load.click();
  await expect(
    page.getByText("Structure loaded.", { exact: false }),
  ).toBeVisible();

  // Use Ketcher's own selection controls. The structure contains just its two port atoms.
  const canvas = page.getByTestId("canvas");
  const box = await canvas.boundingBox();
  if (!box) throw new Error("Ketcher drawing canvas unavailable");
  await page.mouse.click(box.x + 12, box.y + 12);
  await page.keyboard.press("ControlOrMeta+a");
  const fragmentId = "gui-ether-" + randomUUID().slice(0, 8);
  const paletteId = fragmentId + "-palette";
  await page.getByLabel("Fragment ID").fill(fragmentId);
  await page.getByLabel("Fragment name").fill(fragmentId);
  await page.getByRole("button", { name: "Make ports from selection" }).click();
  await expect(page.getByText("Attachment ports validated.")).toBeVisible();
  const template = await page.getByLabel("Fragment template JSON").inputValue();
  expect(JSON.parse(template)).toMatchObject({
    roles: ["linker"],
    ports: [{ map_number: 1 }, { map_number: 2 }],
  });
  await page.getByRole("button", { name: "Save fragment" }).click();
  await expect(page.getByText("Saved " + fragmentId + ".")).toBeVisible();

  await page.getByRole("button", { name: "Palettes", exact: true }).click();
  await page.getByLabel("Palette ID").fill(paletteId);
  await page.getByLabel("Palette name").fill(paletteId);
  await page
    .getByRole("listbox", { name: "Allowed fragments" })
    .selectOption(fragmentId);
  await page.getByRole("button", { name: "Save palette" }).click();
  await expect(
    page.getByText("Saved palette " + paletteId + "."),
  ).toBeVisible();

  const token = await page
    .locator('meta[name="dublbond-session"]')
    .getAttribute("content");
  const headers = { Origin: origin, "X-Dublbond-Session": token ?? "" };
  const project = await request.post("/api/v1/projects", {
    headers,
    data: { title: "Custom ether proof" },
  });
  const path =
    "/api/v1/projects/" + ((await project.json()) as { id: string }).id;
  const drawing = Buffer.from(
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 20" width="100" height="20"><path d="M5 10 H95" fill="none" stroke="black" stroke-width="2"/></svg>',
  );
  expect(
    (await request.post(path + "/source", { headers, data: drawing })).ok(),
  ).toBeTruthy();
  const run = await request.post(path + "/generate", {
    headers,
    data: {
      generation: { mode: "hybrid", palette: paletteId, num_candidates: 3 },
      optimization: {
        effort: "quick",
        evaluation_budget: 10,
        coordinate_budget: 0,
      },
    },
  });
  expect(run.ok()).toBeTruthy();
  const job = ((await run.json()) as { id: string }).id;
  await expect
    .poll(
      async () => {
        const response = await request.get("/api/v1/jobs/" + job, { headers });
        return ((await response.json()) as { valid_candidates: number })
          .valid_candidates;
      },
      { timeout: 25_000 },
    )
    .toBeGreaterThan(0);
  const result = await request.get(path + "/candidates", { headers });
  expect(await result.json()).toMatchObject({
    candidates: expect.arrayContaining([
      expect.objectContaining({
        fragment_ids: expect.arrayContaining([fragmentId]),
        validation: expect.objectContaining({
          valid: true,
          canonical_smiles: expect.stringContaining("O"),
        }),
      }),
    ]),
  });
  expect(external).toEqual([]);
});
