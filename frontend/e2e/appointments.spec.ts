/**
 * Appointments: an administrator schedules a visit with the search pickers,
 * then cancels it through the confirmation dialog (backing out once first).
 */

import { createPatient, expect, pick, signIn, status, test, user } from "./fixtures";

/** `YYYY-MM-DDTHH:mm` for a `datetime-local` input, `days` from now at `hour`. */
function localSlot(days: number, hour: number, minute = 0): string {
  const date = new Date();
  date.setDate(date.getDate() + days);
  date.setHours(hour, minute, 0, 0);
  const pad = (value: number) => String(value).padStart(2, "0");
  return (
    `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}` +
    `T${pad(date.getHours())}:${pad(date.getMinutes())}`
  );
}

test("an administrator schedules an appointment and cancels it after confirming", async ({
  page,
}) => {
  await signIn(page, "admin");
  const patient = await createPatient(page, "Appointment");
  const reason = `Follow-up for ${patient.lastName}`;

  await page.goto("/dashboard/appointments/new");
  await pick(page, "Patient", patient.lastName);
  await pick(page, "Doctor", user("doctor").name);
  await page.getByLabel("Start time").fill(localSlot(2, 10));
  await page.getByLabel("End time").fill(localSlot(2, 10, 30));
  await page.getByLabel("Reason").fill(reason);
  await page.getByRole("button", { name: "Schedule appointment" }).click();
  await expect(page).toHaveURL(/\/dashboard\/appointments\/[0-9a-f-]{36}$/);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(reason);
  await expect(status(page, "Scheduled")).toBeVisible();

  // Backing out of the dialog changes nothing.
  await page.getByRole("button", { name: "Cancel", exact: true }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByRole("heading", { name: "Cancel this appointment?" })).toBeVisible();
  await dialog.getByRole("button", { name: "Keep appointment" }).click();
  await expect(dialog).toBeHidden();
  await expect(status(page, "Scheduled")).toBeVisible();

  // Confirming cancels it, and a cancelled appointment offers no further transitions.
  await page.getByRole("button", { name: "Cancel", exact: true }).click();
  await expect(dialog.getByText("A cancelled appointment cannot be reopened.")).toBeVisible();
  await dialog.getByRole("button", { name: "Cancel appointment" }).click();
  await expect(status(page, "Cancelled")).toBeVisible();
  await expect(page.getByRole("button", { name: "Cancel", exact: true })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Mark completed" })).toHaveCount(0);
});
