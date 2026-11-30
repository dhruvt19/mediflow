/**
 * Proves the automatic CSP-violation fixture is not vacuous: a resource the
 * policy forbids must fail the test. Marked `test.fail()`, so this passes only
 * while the guard really reports violations.
 */

import { test } from "./fixtures";

test("the CSP guard fails a test when the page breaks the policy", async ({ page }) => {
  test.fail();
  await page.goto("/login");
  // img-src allows only 'self', data: and blob:, so this load is blocked and reported.
  await page.evaluate(() => {
    const image = document.createElement("img");
    image.src = "https://csp-guard.invalid/pixel.png";
    document.body.append(image);
  });
  await page.waitForTimeout(500);
});
