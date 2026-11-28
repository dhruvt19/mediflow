"use client";

import MenuItem from "@mui/material/MenuItem";
import Select from "@mui/material/Select";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useTransition } from "react";

export interface FilterOption {
  value: string;
  label: string;
}

/**
 * A table filter that lives in the URL: choosing an option rewrites one
 * query parameter (and returns to page one) so the server page refetches.
 * "" means "no filter" and removes the parameter.
 */
export function QueryFilterSelect({
  param,
  value,
  options,
  label,
}: {
  param: string;
  value: string;
  options: FilterOption[];
  label: string;
}) {
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const [isPending, startTransition] = useTransition();

  function handleChange(next: string) {
    const params = new URLSearchParams(searchParams.toString());
    if (next) params.set(param, next);
    else params.delete(param);
    params.delete("offset");
    const qs = params.toString();
    startTransition(() => router.push(qs ? `${pathname}?${qs}` : pathname, { scroll: false }));
  }

  return (
    <Select
      size="small"
      value={value}
      displayEmpty
      disabled={isPending}
      onChange={(event) => handleChange(String(event.target.value))}
      inputProps={{ "aria-label": label }}
      sx={{ minWidth: 200, height: 34 }}
    >
      {options.map((option) => (
        <MenuItem key={option.value || "all"} value={option.value}>
          {option.label}
        </MenuItem>
      ))}
    </Select>
  );
}
