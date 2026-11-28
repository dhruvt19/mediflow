/**
 * The core clinical journey, in order: an administrator registers a patient,
 * opens an encounter for a doctor with the search pickers and records the
 * intake; the assigned doctor then finds and opens that encounter and tries
 * the AI features on it.
 *
 * The stack runs the backend with APP_ENV=test, so every model call is
 * answered by the deterministic FakeLlmClient and no provider is contacted.
 * It has no knowledge index either, so the AI journeys are covered up to the
 * typed "unavailable" errors the UI shows for that state.
 */

import {
  createPatient,
  expect,
  pick,
  signIn,
  signOut,
  test,
  uniqueName,
  user,
  type CreatedPatient,
} from "./fixtures";

test.describe.serial("patient, encounter and intake", () => {
  let patient: CreatedPatient;
  let encounterPath: string;
  const reason = uniqueName("Persistent cough");
  const chiefComplaint = "Dry cough for three weeks, worse at night";

  test("an administrator adds a patient", async ({ page }) => {
    await signIn(page, "admin");
    patient = await createPatient(page, "Journey");
    await expect(page.getByRole("heading", { level: 1 })).toContainText(patient.lastName);
    await expect(page.getByText("Patient record")).toBeVisible();
  });

  test("an administrator opens an encounter for a doctor with the search pickers", async ({
    page,
  }) => {
    await signIn(page, "admin");
    await page.goto("/dashboard/encounters/new");
    await pick(page, "Patient", patient.lastName);
    await pick(page, "Assigned doctor", user("doctor").name);
    await page.getByLabel("Reason").fill(reason);
    await page.getByRole("button", { name: "Create encounter" }).click();
    await expect(page).toHaveURL(/\/dashboard\/encounters\/[0-9a-f-]{36}$/);
    encounterPath = new URL(page.url()).pathname;
    await expect(page.getByRole("heading", { level: 1 })).toHaveText(reason);
    await expect(page.getByText("No intake recorded")).toBeVisible();
  });

  test("an administrator records the intake", async ({ page }) => {
    await signIn(page, "admin");
    await page.goto(encounterPath);
    await page.getByRole("link", { name: "Record intake" }).click();
    await expect(page).toHaveURL(/\/intake\/new$/);
    await page.getByLabel("Chief complaint").fill(chiefComplaint);
    await page.getByLabel("Allergies").fill("Penicillin");
    await page.getByLabel("Current medications").fill("None");
    await page.getByRole("button", { name: "Record intake" }).click();
    await expect(page).toHaveURL(new RegExp(`${encounterPath}$`));
    const intake = page.getByRole("region", { name: "Intake records" });
    await expect(intake).toContainText(chiefComplaint);
    // Validation is "complete", not "incomplete": the chief complaint is recorded.
    await expect(intake).not.toContainText(/incomplete/i);
    await expect(intake).toContainText(/complete/i);
  });

  test("the assigned doctor sees the encounter and its intake", async ({ page }) => {
    await signIn(page, "doctor");
    await page.goto("/dashboard/encounters");
    await expect(page.getByText(reason)).toBeVisible();
    await page.goto(encounterPath);
    await expect(page.getByRole("heading", { level: 1 })).toHaveText(reason);
    await expect(page.getByRole("region", { name: "Intake records" })).toContainText(
      chiefComplaint
    );
    // Doctors do not edit the intake; that stays with the administrator.
    await expect(page.getByRole("link", { name: "Edit intake" })).toHaveCount(0);
    await signOut(page);
  });

  test("the doctor's AI requests stop at typed unavailable errors and change nothing", async ({
    page,
  }) => {
    // No knowledge index runs in this stack and the fake LLM has no scripted
    // answer for proposals, so both AI features must fail closed and say so.
    await signIn(page, "doctor");
    await page.goto(encounterPath);
    const documentation = page.getByRole("region", { name: "AI documentation workflow" });
    await expect(documentation.getByText("No AI draft yet")).toBeVisible();
    const workflowStart = page.waitForResponse(
      (response) =>
        response.url().endsWith("/api/workflows") && response.request().method() === "POST"
    );
    await documentation.getByRole("button", { name: "Generate AI draft" }).click();
    const workflowResponse = await workflowStart;
    expect(workflowResponse.status()).toBe(503);
    expect(await workflowResponse.json()).toMatchObject({
      error_code: "knowledge_backend_unavailable",
    });
    await expect(documentation.getByRole("alert")).toHaveText(
      "Qdrant and Elasticsearch are unavailable."
    );
    await expect(documentation.getByText("No AI draft yet")).toBeVisible();

    const proposals = page.getByRole("region", { name: "AI Clinical Workflow Assistance" });
    const proposalRequest = page.waitForResponse(
      (response) =>
        response.url().endsWith("/api/clinical-proposals") && response.request().method() === "POST"
    );
    await proposals.getByRole("button", { name: "Generate workflow suggestions" }).click();
    const proposalResponse = await proposalRequest;
    expect(proposalResponse.status()).toBe(502);
    expect(await proposalResponse.json()).toMatchObject({ error_code: "llm_provider_failed" });
    await expect(proposals.getByRole("alert")).not.toBeEmpty();
    await expect(proposals.getByText("No workflow proposals are currently available.")).toBeVisible();

    // Nothing was persisted: the encounter still has no clinical document.
    await page.reload();
    await expect(page.getByText("No clinical documents")).toBeVisible();
    await expect(page.getByText("No AI draft yet")).toBeVisible();
  });
});
