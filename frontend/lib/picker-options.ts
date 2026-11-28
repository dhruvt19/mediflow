import type { PickerOption } from "@/components/ui/SearchPicker";
import type { Patient, UserSummary } from "@/lib/types";

/** "Rao, Asha · 1972-05-10": the date of birth tells namesakes apart. */
export function patientOption(patient: Pick<Patient, "id" | "first_name" | "last_name" | "date_of_birth">): PickerOption {
  return {
    id: patient.id,
    label: `${patient.last_name}, ${patient.first_name} · ${patient.date_of_birth}`,
  };
}

export function doctorOption(user: Pick<UserSummary, "id" | "full_name" | "email">): PickerOption {
  return { id: user.id, label: `${user.full_name} (${user.email})` };
}

/** Narrow an unknown API item to a picker option, for SearchPicker's `toOption`. */
export const patientItemOption = (item: Record<string, unknown>): PickerOption =>
  patientOption(item as unknown as Patient);

export const doctorItemOption = (item: Record<string, unknown>): PickerOption =>
  doctorOption(item as unknown as UserSummary);
