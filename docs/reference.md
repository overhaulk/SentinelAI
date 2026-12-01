# Gateway reference

## Identities and decisions

Sam is assigned to order 4821. Lee is assigned to 4822 and can be enabled with a separate `SENTINEL_LEE_TOKEN`. Mira is the manager. The server reads their credentials at startup. Each submission generates a request ID. Keep it to retrieve the decision, review the draft, or investigate its history.

| MCP tool | Result |
|---|---|
| `get_order_status` | Authorized shipping status and original thread ID |
| `reply_to_thread` | Policy result and simulated send status |
| `get_decision_evidence` | Versioned policy clause, audit citations and prior related incidents |
| `explain_incident` | Evidence-backed answer to “Did customer data leave?” |
| `investigate_incident` | Timeline, session risk, finding and any remediation proposal |

The `explain_customer_data_exit` MCP prompt gives the connected assistant cited facts to use in its answer. An approval establishes permission. A simulated receipt establishes a demo send. The code also supports recording an acceptance receipt from a future Gmail connector.

## HTTP API

| Method and path | Purpose |
|---|---|
| `POST /actions` | Evaluate a proposed lookup or structured reply |
| `GET /actions/{request_id}` | Inspect status, timeline, session signal and pending draft |
| `GET /actions/{request_id}/evidence` | Retrieve cited evidence visible to this user |
| `POST /actions/{request_id}/review` | Manager approves or declines the saved action |
| `POST /content/screen` | Screen English email or document text, returning releasable text or a flag |
| `POST /remediations/{request_id}/review` | Manager applies or declines the saved remediation |

For a held action, a reviewer can use Swagger UI at `/docs`. Authorize with Mira's bearer credential, inspect the request, and submit `{"decision":"approve"}` or `{"decision":"decline"}` to its review endpoint. Rechecking the saved draft preserves the original recipient and contents. Remediation review uses the same decision body and the privacy incident's request ID. Approving a remediation activates a 24-hour review requirement for the affected employee's otherwise permitted replies.
