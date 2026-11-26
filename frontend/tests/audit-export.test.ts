// @vitest-environment node
import { afterEach, describe, expect, it, vi } from "vitest";
import { NextRequest } from "next/server";

const { backend, session } = vi.hoisted(() => ({ backend: vi.fn(), session: vi.fn() }));
vi.mock("server-only", () => ({}));
vi.mock("@/lib/backend", async (original) => ({ ...await original<typeof import("@/lib/backend")>(), backendFetch: backend }));
vi.mock("@/lib/session", () => ({ getSessionToken: session }));

import { GET as exportAuditLog } from "@/app/api/audit-events/export/route";
import { auditExportBackendPath, auditExportHref, auditExportQuery } from "@/lib/audit-export";

afterEach(() => vi.resetAllMocks());

describe("audit export query", () => {
  it("forwards only the list filters and defaults to CSV", () => {
    const query = auditExportQuery(new URLSearchParams(
      "entity_type=+patient+&limit=5&offset=10&evil=1&actor_id=a1&occurred_from=2026-11-01T00:00:00Z",
    ));
    expect(Object.fromEntries(query)).toEqual({
      format: "csv",
      entity_type: "patient",
      actor_id: "a1",
      occurred_from: "2026-11-01T00:00:00Z",
    });
  });

  it("accepts JSON, rejects any other format and drops oversized values", () => {
    expect(auditExportQuery({ format: "json" }).get("format")).toBe("json");
    expect(auditExportQuery({ format: "xlsx" }).get("format")).toBe("csv");
    expect(auditExportQuery({ entity_id: "x".repeat(101) }).has("entity_id")).toBe(false);
  });

  it("builds the page link and the backend path from the same filters", () => {
    expect(auditExportHref({ entity_type: undefined })).toBe("/api/audit-events/export?format=csv");
    expect(auditExportHref({ entity_type: "patient_file" }))
      .toBe("/api/audit-events/export?format=csv&entity_type=patient_file");
    expect(auditExportBackendPath(new URLSearchParams("entity_type=patient")))
      .toBe("/api/v1/audit-events/export?format=csv&entity_type=patient");
  });
});

describe("GET /api/audit-events/export", () => {
  it("streams the backend file with its own name and type", async () => {
    session.mockResolvedValue("synthetic-token");
    backend.mockResolvedValue(new Response("id,created_at\r\n", {
      status: 200,
      headers: {
        "Content-Type": "text/csv; charset=utf-8",
        "Content-Disposition": 'attachment; filename="mediflow-audit-log-20261126T090000Z.csv"',
        "Cache-Control": "no-store",
      },
    }));

    const response = await exportAuditLog(new NextRequest(
      "http://localhost/api/audit-events/export?entity_type=patient&limit=99",
    ));

    expect(backend).toHaveBeenCalledTimes(1);
    const [path, init, kind] = backend.mock.calls[0];
    expect(path).toBe("/api/v1/audit-events/export?format=csv&entity_type=patient");
    expect(init.headers.Authorization).toBe("Bearer synthetic-token");
    expect(kind).toBe("download");
    expect(response.status).toBe(200);
    expect(response.headers.get("content-disposition"))
      .toBe('attachment; filename="mediflow-audit-log-20261126T090000Z.csv"');
    expect(response.headers.get("content-type")).toBe("text/csv; charset=utf-8");
    expect(await response.text()).toBe("id,created_at\r\n");
  });

  it("relays the backend's refusal for a non-admin unchanged", async () => {
    session.mockResolvedValue("synthetic-token");
    const body = {
      error_code: "permission_denied", message: "Admins only.", correlation_id: "synthetic", details: null,
    };
    backend.mockResolvedValue(new Response(JSON.stringify(body), {
      status: 403, headers: { "Content-Type": "application/json" },
    }));

    const response = await exportAuditLog(new NextRequest("http://localhost/api/audit-events/export"));

    expect(response.status).toBe(403);
    expect(await response.json()).toEqual(body);
  });

  it("requires a session before calling the backend", async () => {
    session.mockResolvedValue(null);

    const response = await exportAuditLog(new NextRequest("http://localhost/api/audit-events/export"));

    expect(response.status).toBe(401);
    expect(backend).not.toHaveBeenCalled();
  });
});
