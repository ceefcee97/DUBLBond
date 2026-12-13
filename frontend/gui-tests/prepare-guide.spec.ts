import { expect, test } from "@playwright/test";

test("offers a readable guide beside the preparation controls", async ({
  page,
}, testInfo) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Open butterfly example" }).click();

  const prepare = page.getByRole("region", { name: "Prepare and generate" });
  const guide = prepare.getByRole("complementary", {
    name: "What each setting does",
  });
  const mode = prepare.getByRole("combobox", { name: "Mode", exact: true });
  await expect(guide).toBeVisible();
  await expect(mode).toHaveAccessibleDescription(
    /trace the drawing with bonds/,
  );
  await expect(
    prepare.getByRole("combobox", { name: "Preparation view" }),
  ).toHaveAccessibleDescription(/Chooses what the preview shows/);
  await expect(
    prepare.getByRole("checkbox", { name: "Geometry features" }),
  ).toHaveAccessibleDescription(/Shows extra details/);

  await prepare.getByText("Advanced settings", { exact: true }).click();
  await expect(
    prepare.getByRole("spinbutton", { name: "Molecular resolution" }),
  ).toHaveAccessibleDescription(/how closely bonds are spaced/);
  await expect(
    prepare.getByRole("combobox", { name: "Connectivity" }),
  ).toHaveAccessibleDescription(/require one connected molecule/);
  await prepare.getByText("Configuration JSON", { exact: true }).click();
  await expect(
    prepare.getByRole("textbox", { name: "Configuration overrides" }),
  ).toHaveAccessibleDescription(/override settings with JSON/);

  const desktopMode = await mode.boundingBox();
  const desktopGuide = await guide.boundingBox();
  expect(desktopMode).not.toBeNull();
  expect(desktopGuide).not.toBeNull();
  expect(desktopGuide!.x).toBeGreaterThan(desktopMode!.x + desktopMode!.width);
  expect(Math.abs(desktopGuide!.y - desktopMode!.y)).toBeLessThan(40);
  await prepare.screenshot({
    path: testInfo.outputPath("settings-guide-wide.png"),
  });

  await page.setViewportSize({ width: 390, height: 844 });
  const mobileGuide = await guide.boundingBox();
  const advanced = await prepare
    .getByRole("spinbutton", { name: "Visual weight" })
    .boundingBox();
  expect(mobileGuide).not.toBeNull();
  expect(advanced).not.toBeNull();
  expect(mobileGuide!.y).toBeGreaterThan(advanced!.y + advanced!.height);
  expect(mobileGuide!.x + mobileGuide!.width).toBeLessThanOrEqual(390);
});
