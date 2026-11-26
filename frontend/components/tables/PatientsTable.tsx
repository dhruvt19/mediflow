"use client";

import type { GridColDef } from "@mui/x-data-grid";
import { Eye, Pencil } from "lucide-react";

import { PaginatedDataGrid } from "@/components/data-grid/PaginatedDataGrid";
import { PersonCell, RowActions } from "@/components/tables/cells";

/** One directory row, display strings pre-formatted on the server. */
export interface PatientRow {
  id: string;
  /** "Last, First" — directory order. */
  name: string;
  /** "First Last" — for initials. */
  fullName: string;
  dateOfBirth: string;
  age: number | null;
  sex: string;
  phone: string;
  email: string | null;
  addedAt: string;
  addedLabel: string;
}

const COLUMNS: GridColDef<PatientRow>[] = [
  {
    field: "name",
    headerName: "Patient",
    flex: 1.4,
    minWidth: 220,
    renderCell: ({ row }) => (
      <PersonCell
        name={row.name}
        avatarName={row.fullName}
        href={`/dashboard/patients/${row.id}`}
      />
    ),
  },
  {
    field: "dateOfBirth",
    headerName: "Date of birth",
    flex: 0.9,
    minWidth: 140,
    renderCell: ({ row }) => (
      <span>
        {row.dateOfBirth}
        {row.age !== null && <span className="cell-sub"> · {row.age}y</span>}
      </span>
    ),
  },
  {
    field: "sex",
    headerName: "Sex",
    flex: 0.6,
    minWidth: 100,
    renderCell: ({ value }) => <span className="capitalize">{value as string}</span>,
  },
  { field: "phone", headerName: "Phone", flex: 0.9, minWidth: 140 },
  {
    field: "email",
    headerName: "Email",
    flex: 1.2,
    minWidth: 180,
    renderCell: ({ value }) => (value ? <span>{value as string}</span> : <span className="cell-muted">—</span>),
  },
  {
    field: "addedAt",
    headerName: "Added",
    flex: 0.8,
    minWidth: 120,
    renderCell: ({ row }) => <span className="cell-muted">{row.addedLabel}</span>,
  },
  {
    field: "actions",
    headerName: "Actions",
    width: 110,
    sortable: false,
    align: "right",
    headerAlign: "right",
    renderCell: ({ row }) => (
      <RowActions
        actions={[
          { label: `View ${row.name}`, href: `/dashboard/patients/${row.id}`, icon: Eye },
          {
            label: `Edit ${row.name}`,
            href: `/dashboard/patients/${row.id}/edit`,
            icon: Pencil,
            tone: "primary",
          },
        ]}
      />
    ),
  },
];

export function PatientsTable({
  rows,
  total,
  limit,
  offset,
  search,
}: {
  rows: PatientRow[];
  total: number;
  limit: number;
  offset: number;
  search: string;
}) {
  return (
    <PaginatedDataGrid
      label="Patients"
      rows={rows}
      columns={COLUMNS}
      total={total}
      limit={limit}
      offset={offset}
      search={{ param: "search", value: search, placeholder: "Search patients by name" }}
      emptyTitle={search ? `No patients match “${search}”` : "No patients on record"}
      emptyBody={
        search
          ? "Check the spelling, or add the patient if they are new."
          : "Add the first patient to start building the directory."
      }
    />
  );
}
