/**
 * SweetAlert2, themed to MediFlow and loaded on demand.
 *
 * Every confirmation and transient notice in the app goes through these
 * three functions so wording, button order and styling stay consistent:
 *
 * - `confirmAction` — a modal question before a consequential change.
 *   Danger confirmations focus "Cancel" so Enter never destroys anything.
 * - `notifySuccess` — a short, non-blocking toast after a change succeeded.
 * - `notifyError`   — a modal for failures the user must read.
 *
 * Inline `ErrorBanner`s stay where they are: they keep the error next to
 * the control that caused it and are announced by screen readers.
 *
 * The library is imported lazily so it never runs during server rendering
 * and costs nothing until the first dialog.
 */

type SweetAlert = typeof import("sweetalert2").default;

let swalPromise: Promise<SweetAlert> | null = null;

function loadSwal(): Promise<SweetAlert> {
  swalPromise ??= import("sweetalert2").then((module) => module.default);
  return swalPromise;
}

const BASE_CLASSES = {
  popup: "mf-swal",
  title: "mf-swal-title",
  htmlContainer: "mf-swal-text",
  actions: "mf-swal-actions",
  cancelButton: "btn btn-secondary",
} as const;

export type ConfirmTone = "primary" | "danger";

export interface ConfirmOptions {
  title: string;
  text?: string;
  confirmLabel: string;
  cancelLabel?: string;
  tone?: ConfirmTone;
}

export async function confirmAction({
  title,
  text,
  confirmLabel,
  cancelLabel = "Cancel",
  tone = "primary",
}: ConfirmOptions): Promise<boolean> {
  const Swal = await loadSwal();
  const result = await Swal.fire({
    title,
    text,
    icon: tone === "danger" ? "warning" : "question",
    showCancelButton: true,
    confirmButtonText: confirmLabel,
    cancelButtonText: cancelLabel,
    reverseButtons: true,
    focusCancel: tone === "danger",
    buttonsStyling: false,
    customClass: {
      ...BASE_CLASSES,
      confirmButton: tone === "danger" ? "btn btn-danger" : "btn btn-primary",
    },
  });
  return result.isConfirmed;
}

export async function notifySuccess(title: string, text?: string): Promise<void> {
  const Swal = await loadSwal();
  await Swal.fire({
    toast: true,
    position: "top-end",
    icon: "success",
    title,
    text,
    timer: 2600,
    timerProgressBar: true,
    showConfirmButton: false,
    customClass: { popup: "mf-swal mf-swal-toast", title: "mf-swal-title" },
  });
}

export async function notifyError(title: string, text?: string): Promise<void> {
  const Swal = await loadSwal();
  await Swal.fire({
    icon: "error",
    title,
    text,
    confirmButtonText: "OK",
    buttonsStyling: false,
    customClass: { ...BASE_CLASSES, confirmButton: "btn btn-primary" },
  });
}
