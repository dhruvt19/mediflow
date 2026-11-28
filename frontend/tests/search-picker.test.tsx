/**
 * AUD-033: pickers search the backend, so a record beyond the first page can
 * be chosen.
 */

import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { SearchPicker } from "@/components/ui/SearchPicker";
import { patientItemOption, patientOption } from "@/lib/picker-options";

const FIRST_PAGE = [
  { id: "p-1", first_name: "Asha", last_name: "Rao", date_of_birth: "1980-01-01" },
];
const PATIENT_101 = {
  id: "p-101",
  first_name: "Aarav",
  last_name: "Mehra",
  date_of_birth: "1972-05-10",
};

const reply = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function renderPicker(onChange = vi.fn()) {
  render(
    <SearchPicker
      label="Patient"
      endpoint="/api/patients"
      toOption={patientItemOption}
      initialOptions={FIRST_PAGE.map(patientOption)}
      value=""
      onChange={onChange}
    />
  );
  return { onChange, input: screen.getByRole("combobox", { name: /Patient/ }) };
}

describe("SearchPicker", () => {
  it("offers the server-rendered first page before any typing", () => {
    vi.stubGlobal("fetch", vi.fn());
    const { input } = renderPicker();

    fireEvent.mouseDown(input);

    expect(screen.getByText("Rao, Asha · 1980-01-01")).toBeTruthy();
    expect(fetch).not.toHaveBeenCalled();
  });

  it("searches the backend and lets the user pick a record beyond the first page", async () => {
    const fetchMock = vi.fn().mockImplementation(async () => reply({ items: [PATIENT_101] }));
    vi.stubGlobal("fetch", fetchMock);
    const { input, onChange } = renderPicker();

    const user = userEvent.setup();
    await user.click(input);
    await user.type(input, "Mehra");

    const option = await screen.findByText("Mehra, Aarav · 1972-05-10");
    // Debounced: one request for the finished word, not one per keystroke.
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const url = new URL(String(fetchMock.mock.calls[0][0]), "http://localhost");
    expect(url.pathname).toBe("/api/patients");
    expect(url.searchParams.get("search")).toBe("Mehra");
    await user.click(option);
    expect(onChange).toHaveBeenCalledWith("p-101");
  });

  it("says so when the search fails instead of showing no matches", async () => {
    vi.stubGlobal("fetch", vi.fn().mockImplementation(async () => reply({}, 503)));
    const { input } = renderPicker();

    const user = userEvent.setup();
    await user.click(input);
    await user.type(input, "Mehra");

    await waitFor(() =>
      expect(screen.getByText("Search is unavailable right now. Try again.")).toBeTruthy()
    );
  });
});
