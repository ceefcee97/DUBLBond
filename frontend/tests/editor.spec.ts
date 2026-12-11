import { spawnSync } from "node:child_process";
import { writeFile } from "node:fs/promises";
import { resolve } from "node:path";
import { expect, test } from "@playwright/test";
import { origin } from "../playwright.config";
import type { PortSnapshot } from "../src/ports";

test("exports and reimports a selected port with external requests blocked", async ({
  page,
  context,
}, testInfo) => {
  const externalRequests: string[] = [];
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await context.route("**/*", (route) => {
    if (new URL(route.request().url()).origin === origin)
      return route.continue();
    externalRequests.push(route.request().url());
    return route.abort("blockedbyclient");
  });
  await page.goto("/spike.html");
  await expect(page.getByText("Editor ready")).toBeVisible();
  const load = page.getByRole("button", { name: "Load molecule" });
  const exportPort = page.getByRole("button", {
    name: "Export selected atom as port",
  });
  const exportMolecule = page.getByRole("button", { name: "Export molecule" });
  const input = page.getByLabel("Molecule (SMILES or MOL)");
  const smiles = page.getByLabel("SMILES", { exact: true });
  const molOutput = page.getByLabel("V3000 MOL");
  const portOutput = page.getByLabel("Port metadata");
  await load.click();
  await expect(smiles).toHaveValue("CCO");

  await exportPort.click();
  await expect(page.getByRole("alert")).toHaveText(
    "Select one atom to define a port.",
  );
  const selectedId = await page.evaluate(() => {
    const editor = window.dublbondEditor?.editor;
    if (!editor) throw new Error("Editor unavailable");
    const match = [...editor.struct().atoms].find(
      ([, atom]) => atom.label === "O",
    );
    if (!match) throw new Error("Oxygen missing");
    editor.selection({ atoms: [match[0]] });
    return match[0];
  });
  await exportPort.click();
  await expect(molOutput).toHaveValue(/V3000/);
  const mol = await molOutput.inputValue();
  const port = JSON.parse(await portOutput.inputValue()) as PortSnapshot;
  expect(port).toEqual({
    atomMap: 1,
    direction: [1, 0],
    bondOrders: [1],
    required: false,
    cap: "implicit-hydrogen",
  });
  expect(
    await page.evaluate(
      (id) => window.dublbondEditor?.editor.struct().atoms.get(id)?.aam,
      selectedId,
    ),
  ).toBe(0);

  const molPath = testInfo.outputPath("port.mol");
  await writeFile(molPath, mol);
  await writeFile(
    testInfo.outputPath("port.json"),
    JSON.stringify(port, null, 2),
  );
  const python = process.env.DUBLBOND_SPIKE_PYTHON;
  const args = [
    "-m",
    "benchmarks.spikes.editor",
    molPath,
    "--map",
    String(port.atomMap),
  ];
  const result = spawnSync(
    python ?? "uv",
    python ? args : ["run", "--locked", "python", ...args],
    {
      cwd: resolve(".."),
      encoding: "utf8",
    },
  );
  expect(result.status, result.stderr || result.error?.message).toBe(0);
  expect(JSON.parse(result.stdout)).toMatchObject({
    mapped_element: "O",
    template: "CCO[*:1]",
    capped: "CCO",
    assembled: "CCOC",
  });
  await writeFile(testInfo.outputPath("rdkit.json"), result.stdout);

  await input.fill(mol);
  await load.click();
  await expect
    .poll(() =>
      page.evaluate(() => {
        const atoms = window.dublbondEditor?.editor.struct().atoms.values();
        return [...(atoms ?? [])].find((atom) => atom.aam === 1)?.label;
      }),
    )
    .toBe("O");
  await page.screenshot({
    path: testInfo.outputPath("editor.png"),
    fullPage: true,
  });

  await input.fill("C[C@H](F)Cl");
  await load.click();
  await expect(smiles).toHaveValue(/@/);
  const beforeStereo = await smiles.inputValue();
  await exportMolecule.click();
  await expect(molOutput).toHaveValue(/V3000/);
  await input.fill(await molOutput.inputValue());
  await load.click();
  await expect(load).toBeEnabled();
  await expect(smiles).toHaveValue(beforeStereo);
  expect(externalRequests).toEqual([]);
  expect(errors).toEqual([]);
});

test("draws a bond on the canvas and edits its order", async ({
  page,
  context,
}) => {
  await context.route("**/*", (route) =>
    new URL(route.request().url()).origin === origin
      ? route.continue()
      : route.abort(),
  );
  await page.goto("/spike.html");
  await expect(page.getByText("Editor ready")).toBeVisible();

  const canvas = page.getByTestId("canvas");
  const box = await canvas.boundingBox();
  if (!box) throw new Error("Drawing canvas unavailable");
  const x = box.x + box.width / 2;
  const y = box.y + box.height / 2;
  await page.getByRole("button", { name: "Single Bond (1)" }).click();
  await page.mouse.move(x - 24, y);
  await page.mouse.down();
  await page.mouse.move(x + 24, y, { steps: 8 });
  await page.mouse.up();

  const exportMolecule = page.getByRole("button", { name: "Export molecule" });
  const smiles = page.getByLabel("SMILES", { exact: true });
  await exportMolecule.click();
  await expect(smiles).toHaveValue("CC");

  await page.getByRole("button", { name: "Single Bond (1)" }).click();
  await page.mouse.click(x, y);
  await exportMolecule.click();
  await expect(smiles).toHaveValue("C=C");
});
