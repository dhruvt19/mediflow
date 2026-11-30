"use client";

import type { GridColDef } from "@mui/x-data-grid";
import { ArrowUpRight } from "lucide-react";

import { PaginatedDataGrid } from "@/components/data-grid/PaginatedDataGrid";
import { PersonCell, RowActions, StackCell } from "@/components/tables/cells";
import { StatusBadge } from "@/components/ui/StatusBadge";

export interface AppointmentRow {
  id: string;
  patientName: string | null;
  reason: string;
  start: string;
  startLabel: string;
  endLabel: string;
  status: string;
}

const COLUMNS: GridColDef<AppointmentRow>[] = [
  {
    field: "patientName",
    headerName: "Patient",
    flex: 1,
    minWidth: 200,
    renderCell: ({ row }) => <PersonCell name={row.patientName} />,
  },
  {
    field: "reason",
    headerName: "Reason",
    flex: 1.8,
    minWidth: 240,
    renderCell: ({ row }) => (
      <StackCell primary={row.reason} href={`/dashboard/appointments/${row.id}`} />
    ),
  },
  {
    field: "start",
    headerName: "When",
    flex: 1.1,
    minWidth: 200,
    renderCell: ({ row }) => (
      <StackCell primary={row.startLabel} secondary={`Ends ${row.endLabel}`} />
    ),
  },
  {
    field: "status",
    headerName: "Status",
    flex: 0.7,
    minWidth: 140,
    renderCell: ({ row }) => <StatusBadge status={row.status} />,
  },
  {
    field: "actions",
    headerName: "Actions",
    width: 90,
    sortable: false,
    align: "right",
    headerAlign: "right",
    renderCell: ({ row }) => (
      <RowActions
        actions={[
          {
            label: "Open appointment",
            href: `/dashboard/appointments/${row.id}`,
            icon: ArrowUpRight,
            tone: "primary",
          },
        ]}
      />
    ),
  },
];

export function AppointmentsTable({
  rows,
  total,
  limit,
  offset,
}: {
  rows: AppointmentRow[];
  total: number;
  limit: number;
  offset: number;
}) {
  return (
    <PaginatedDataGrid
      label="Appointments"
      rows={rows}
      columns={COLUMNS}
      total={total}
      limit={limit}
      offset={offset}
      emptyTitle="No appointments found"
      emptyBody="Scheduled appointments will appear here."
    />
  );
}
