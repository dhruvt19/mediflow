"use client";

import Autocomplete from "@mui/material/Autocomplete";
import CircularProgress from "@mui/material/CircularProgress";
import TextField from "@mui/material/TextField";
import { useEffect, useRef, useState } from "react";

export interface PickerOption {
  id: string;
  label: string;
}

interface SearchPickerProps {
  /** Visible label, also the accessible name of the combobox. */
  label: string;
  /** BFF search endpoint, e.g. `/api/patients`; `search` and `limit` are appended. */
  endpoint: string;
  /** Extra fixed query parameters, e.g. `{ role: "doctor" }`. */
  params?: Record<string, string>;
  /** Turns one item of the endpoint's `items` page into an option. */
  toOption: (item: Record<string, unknown>) => PickerOption;
  /** Options shown before the user types (the first page rendered by the server). */
  initialOptions: PickerOption[];
  value: string;
  onChange: (id: string) => void;
  required?: boolean;
  placeholder?: string;
}

const PAGE = 20;
const DEBOUNCE_MS = 250;

/**
 * A searchable, accessible picker (AUD-033).
 *
 * The old `<select>` loaded the first 100 patients or doctors once, so record
 * number 101 could never be chosen. This combobox shows the server-rendered
 * first page immediately and queries the backend as the user types, so every
 * record is reachable however many there are.
 */
export function SearchPicker({
  label,
  endpoint,
  params,
  toOption,
  initialOptions,
  value,
  onChange,
  required = false,
  placeholder,
}: SearchPickerProps) {
  const [input, setInput] = useState("");
  const [results, setResults] = useState<PickerOption[]>([]);
  const [selected, setSelected] = useState<PickerOption | null>(
    initialOptions.find((option) => option.id === value) ?? null
  );
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const requestId = useRef(0);
  const paramsKey = JSON.stringify(params ?? {});

  const term = input.trim();
  // Searching only while the user types something other than the current
  // choice; otherwise show the first page the server rendered.
  const searching = Boolean(term) && term !== selected?.label;
  const options = searching ? results : initialOptions;

  useEffect(() => {
    if (!searching) return;
    const current = ++requestId.current;
    const controller = new AbortController();
    const timer = window.setTimeout(async () => {
      setLoading(true);
      setError(null);
      try {
        const query = new URLSearchParams({
          ...(JSON.parse(paramsKey) as Record<string, string>),
          search: term,
          limit: String(PAGE),
        });
        const response = await fetch(`${endpoint}?${query.toString()}`, {
          signal: controller.signal,
          cache: "no-store",
        });
        if (!response.ok) throw new Error(`Search failed (${response.status}).`);
        const page = (await response.json()) as { items?: Record<string, unknown>[] };
        if (current === requestId.current) setResults((page.items ?? []).map(toOption));
      } catch (caught) {
        if ((caught as Error).name !== "AbortError" && current === requestId.current) {
          setError("Search is unavailable right now. Try again.");
        }
      } finally {
        if (current === requestId.current) setLoading(false);
      }
    }, DEBOUNCE_MS);
    return () => {
      controller.abort();
      window.clearTimeout(timer);
    };
    // toOption is stable per render site.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [term, searching, endpoint, paramsKey]);

  return (
    <Autocomplete
      options={options}
      value={selected}
      inputValue={input}
      loading={searching && loading}
      filterOptions={(items) => items}
      isOptionEqualToValue={(option, chosen) => option.id === chosen.id}
      getOptionLabel={(option) => option.label}
      noOptionsText={searching && !loading ? "No matches" : "Type to search"}
      onInputChange={(_event, next) => setInput(next)}
      onChange={(_event, option) => {
        setSelected(option);
        onChange(option?.id ?? "");
      }}
      renderInput={(inputParams) => (
        <TextField
          {...inputParams}
          label={label}
          required={required}
          placeholder={placeholder}
          error={Boolean(error)}
          helperText={error ?? undefined}
          slotProps={{
            ...inputParams.slotProps,
            input: {
              ...inputParams.slotProps?.input,
              endAdornment: (
                <>
                  {loading ? <CircularProgress size={16} aria-label="Searching" /> : null}
                  {inputParams.slotProps?.input?.endAdornment}
                </>
              ),
            },
          }}
        />
      )}
    />
  );
}
