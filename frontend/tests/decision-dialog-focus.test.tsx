/**
 * AUD-043: the decision dialog puts keyboard focus where the user can act —
 * the text field when one is required, the confirm button only for "Accept".
 */

import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";

import { DecisionDialog, type DecisionMode } from "@/components/proposals/DecisionDialog";

afterEach(() => cleanup());

function open(mode: DecisionMode) {
  render(
    <DecisionDialog
      mode={mode}
      action="Book a follow-up visit in two weeks"
      submitting={false}
      onCancel={vi.fn()}
      onConfirm={vi.fn()}
    />
  );
}

describe("DecisionDialog focus", () => {
  it.each<DecisionMode>(["rejected", "modified"])("%s focuses the text field", (mode) => {
    open(mode);
    const field = screen.getByRole("textbox");
    expect(document.activeElement).toBe(field);
    // The confirm button is disabled until text is entered; focus must not sit on it.
    expect((document.activeElement as HTMLElement).tagName).toBe("TEXTAREA");
  });

  it("accepted focuses the enabled Accept button", () => {
    open("accepted");
    const accept = screen.getByRole("button", { name: "Accept" });
    expect(document.activeElement).toBe(accept);
    expect(accept.hasAttribute("disabled")).toBe(false);
  });
});
