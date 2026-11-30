/**
 * Knowledge search. The throwaway stack has no Elasticsearch, Qdrant or local
 * models (they point at a closed port), so a search must end in the page's
 * typed error banner rather than a crash or a hang.
 */

import { expect, signIn, test } from "./fixtures";

test("the knowledge search page loads and reports an unavailable index plainly", async ({
  page,
}) => {
  await signIn(page, "doctor");
  await page.getByRole("link", { name: "Knowledge search" }).first().click();
  await expect(page).toHaveURL(/\/dashboard\/knowledge$/);
  await expect(page.getByRole("heading", { name: "Knowledge search", level: 1 })).toBeVisible();
  const form = page.getByRole("form", { name: "Knowledge search" });
  await expect(form).toBeVisible();

  await form.getByRole("button", { name: "Low blood sugar" }).click();
  const retrieval = page.waitForResponse(
    (response) =>
      response.url().endsWith("/api/knowledge/retrieve") && response.request().method() === "POST"
  );
  await form.getByRole("button", { name: "Search protocols" }).click();
  const response = await retrieval;
  expect(response.status()).toBe(503);
  expect(await response.json()).toMatchObject({ error_code: "knowledge_backend_unavailable" });
  // Scoped to the page content: Next.js' route announcer is also an alert.
  await expect(page.getByRole("main").getByRole("alert")).toHaveText(
    "Qdrant and Elasticsearch are unavailable."
  );
  await expect(page.getByRole("region", { name: "Search results" })).toHaveCount(0);
});
