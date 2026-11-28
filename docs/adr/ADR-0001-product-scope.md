# ADR-0001: Product scope — billing, the MCP gateway and the graph's action node

- **Status:** Accepted, 27 November 2026
- **Context:** independent audit finding AUD-037 ("scope drift and dead paths")
- **Deciders:** project owner (via the remediation request of 27 Nov 2026) and the engineering agent

## Context

The audit found three things that were built but not decided:

1. **Billing** (invoices, lines, payments) is a full module although the original
   product requirements (PRGD §32.2) placed billing out of scope.
2. **The MCP gateway** (`backend/app/mcp/`) is constructed at API startup but has no
   production caller: no route, job or agent uses it.
3. **The LangGraph `workflow_action` node** ran `MockWorkflowActionService` in the
   production graph, so every approved workflow's checkpoint recorded a "mocked"
   action, while real actions are executed by the separate Workflow Action API.

## Decision

1. **Billing stays in scope, as a supported extension.** It is used in the end-to-end
   demonstration (issue an invoice, record a payment), it is covered by tests
   (including the void/payment race fixed under AUD-012), and it follows the same
   access policy, audit and idempotency rules as the clinical modules. It is not a
   claim of practice-management completeness: no insurance claims, no tax rules, no
   accounting export. Changes to it follow the same review bar as clinical code.
2. **The MCP gateway is experimental and disabled by default.** It is kept (it is
   tested and isolates tool access behind capability profiles), but the API builds
   it only when `MCP_GATEWAY_ENABLED=true`. Enabling it in an environment requires a
   production caller, a threat review of the exposed tools, and this ADR to be
   superseded.
3. **No mock in the production graph.** The `workflow_action` node now uses
   `ApprovalCompletionService`: approval completes the workflow and the checkpoint
   states, truthfully, that no action ran automatically. Follow-up actions remain a
   deliberate human-in-the-loop step through the Workflow Action API, which executes
   each action exactly once and records it in PostgreSQL. `MockWorkflowActionService`
   remains in `app/orchestration/mocks.py` for isolated graph tests only.

## Consequences

- Operators see no unused network-capable component at startup unless they opt in.
- Checkpoints written before this change still carry `mock: true` in
  `workflow_action_result`; readers must not treat that flag as meaningful for
  historical workflows.
- Removing billing later would be a product decision recorded by superseding this ADR,
  not a silent deletion.
