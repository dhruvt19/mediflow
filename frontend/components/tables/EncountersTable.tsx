"use client";

import type { GridColDef } from "@mui/x-data-grid";
import { ArrowUpRight } from "lucide-react";
import type { ReactNode } from "react";

import { PaginatedDataGrid } from "@/components/data-grid/PaginatedDataGrid";
import { PersonCell, RowActions, StackCell } from "@/components/tables/cells";
import { StatusBadge } from "@/components/ui/StatusBadge";

export interface EncounterRow {
  id: string;
  patientId: string;
  patientName: string | null;
  reason: string;
  status: string;
  createdAt: string;
  createdLabel: string;
}

const COLUMNS: GridColDef<EncounterRow>[] = [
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
    flex: 2,
    minWidth: 260,
    renderCell: ({ row }) => (
      <StackCell primary={row.reason} href={`/dashboard/encounters/${row.id}`} />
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
    field: "createdAt",
    headerName: "Created",
    flex: 0.9,
    minWidth: 170,
    renderCell: ({ row }) => <span className="cell-muted">{row.createdLabel}</span>,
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
            label: "Open encounter workspace",
            href: `/dashboard/encounters/${row.id}`,
            icon: ArrowUpRight,
            tone: "primary",
          },
        ]}
      />
    ),
  },
];

export function EncountersTable({
  rows,
  total,
  limit,
  offset,
  toolbar,
  emptyTitle,
  emptyBody,
}: {
  rows: EncounterRow[];
  total: number;
  limit: number;
  offset: number;
  toolbar?: ReactNode;
  emptyTitle: string;
  emptyBody: string;
}) {
  return (
    <PaginatedDataGrid
      label="Encounters"
      rows={rows}
      columns={COLUMNS}
      total={total}
      limit={limit}
      offset={offset}
      toolbar={toolbar}
      emptyTitle={emptyTitle}
      emptyBody={emptyBody}
    />
  );
}
