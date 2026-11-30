"use client";

import type { GridColDef } from "@mui/x-data-grid";
import { FileSearch } from "lucide-react";
import type { ReactNode } from "react";

import { PaginatedDataGrid } from "@/components/data-grid/PaginatedDataGrid";
import { PersonCell, RowActions, StackCell } from "@/components/tables/cells";
import { StatusBadge } from "@/components/ui/StatusBadge";

export interface DocumentRow {
  id: string;
  typeLabel: string;
  patientName: string | null;
  status: string;
  version: number;
  updatedAt: string;
  updatedLabel: string;
}

const COLUMNS: GridColDef<DocumentRow>[] = [
  {
    field: "typeLabel",
    headerName: "Document",
    flex: 1.3,
    minWidth: 220,
    renderCell: ({ row }) => (
      <StackCell
        primary={row.typeLabel}
        secondary={`Version ${row.version}`}
        href={`/dashboard/documents/${row.id}`}
      />
    ),
  },
  {
    field: "patientName",
    headerName: "Patient",
    flex: 1,
    minWidth: 200,
    renderCell: ({ row }) => <PersonCell name={row.patientName} />,
  },
  {
    field: "status",
    headerName: "Status",
    flex: 0.8,
    minWidth: 150,
    renderCell: ({ row }) => <StatusBadge status={row.status} />,
  },
  {
    field: "updatedAt",
    headerName: "Updated",
    flex: 0.9,
    minWidth: 170,
    renderCell: ({ row }) => <span className="cell-muted">{row.updatedLabel}</span>,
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
            label: row.status === "pending_review" ? "Review document" : "Open document",
            href: `/dashboard/documents/${row.id}`,
            icon: FileSearch,
            tone: "primary",
          },
        ]}
      />
    ),
  },
];

export function DocumentsTable({
  rows,
  total,
  limit,
  offset,
  toolbar,
  emptyTitle,
  emptyBody,
}: {
  rows: DocumentRow[];
  total: number;
  limit: number;
  offset: number;
  toolbar?: ReactNode;
  emptyTitle: string;
  emptyBody: string;
}) {
  return (
    <PaginatedDataGrid
      label="Documents"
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
