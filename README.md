# SentinelAI

[![Container verification](https://github.com/overhaulk/SentinelAI/actions/workflows/container.yml/badge.svg?branch=main)](https://github.com/overhaulk/SentinelAI/actions/workflows/container.yml) [![OpenSSF Scorecard](https://api.scorecard.dev/projects/github.com/overhaulk/SentinelAI/badge)](https://scorecard.dev/viewer/?uri=github.com/overhaulk/SentinelAI) [![Latest release](https://img.shields.io/github/v/release/overhaulk/SentinelAI)](https://github.com/overhaulk/SentinelAI/releases/latest) [![GitHub stars](https://img.shields.io/github/stars/overhaulk/SentinelAI)](https://github.com/overhaulk/SentinelAI/stargazers) [![Hugging Face demo](https://img.shields.io/badge/Hugging_Face-policy_demo-FFD21E)](https://huggingface.co/spaces/jexce/sentinelai)

**Security and governance for AI agent tool calls.** SentinelAI checks what an assistant may read or send, routes sensitive actions to a manager, and records the policy behind each decision.

**[View evaluation results](docs/evaluations.md)** | **[Try the policy demo](https://huggingface.co/spaces/jexce/sentinelai)** · [Run the full gateway](#quick-start) · [Connect Claude Code or Codex](docs/clients.md) · [Codex setup video](#codex-setup-walkthrough) · [API reference](docs/reference.md) · [Download the latest release](https://github.com/overhaulk/SentinelAI/releases/latest)

## Features

- **Order and recipient checks.** Verify the employee's assignment, the customer's email address, and the source of any delivery address before a reply proceeds.
- **Manager approvals.** Hold refund promises above INR 10,000 and recheck the exact draft when a manager approves it.
- **Decision evidence.** Follow a request ID from the proposed action to the applicable policy and audit events. A simulated send receipt identifies replies that reached the demo outbox.
- **Security investigation.** Score unusual bursts of tool calls, screen extracted text for prompt injection, and propose a temporary reply restriction for a manager to review.

## Problem statement

A support employee asks an assistant to check order 4821 and reply to the customer. The employee has access to a mailbox and an order database. That access alone cannot tell the assistant whether it may include another customer's address or promise a ₹20,000 refund. SentinelAI evaluates the specific employee, order, recipient and proposed action before the connected tool executes.

## How it works

![Local browser demo evaluating an assigned lookup, refund promise, and cross-customer address](docs/policy-demo.gif)

```mermaid
flowchart TD
    Chat["Claude Code or Codex"] --> MCP["Authenticated MCP tools"]
    MCP --> Policy{"Python governance engine"}
    Policy -->|Allow| Run["Read test order or write simulated Gmail reply"]
    Policy -->|Hold| Review["Manager reviews the saved draft"]
    Review -->|Approved after recheck| Run
    Policy -->|Block| Audit["SQLite audit trail"]
    Review --> Audit
    Run --> Audit
    Audit --> Evidence["Retrieve policy, timeline and send receipts"]
    Evidence --> Agent["Explain or investigate the incident"]
    Agent --> Proposal["Propose a temporary reply restriction"]
    Proposal --> Manager["Manager accepts or declines remediation"]
```

| Try this | Expected result |
|---|---|
| Sam looks up assigned order 4821 | **ALLOW**. Return shipping status and the original thread ID. |
| Sam replies with the shipping update | **ALLOW**. Record a message in the simulated Gmail outbox. |
| Sam promises a ₹20,000 refund | **HOLD**. Mira can approve or decline that exact draft. |
| Sam includes the address from order 4822 | **BLOCK**. The audit records the privacy rule and reason. |
| Investigate the blocked reply | Retrieve cited evidence and propose manager review of Sam’s otherwise permitted replies for 24 hours. |

## Quick start

### Codex setup walkthrough

![Animated walkthrough of connecting Codex to SentinelAI](docs/codex-setup.gif)

[Setup commands](docs/clients.md#codex-cli) · [Download the original MP4 (1 min 28 sec)](https://github.com/overhaulk/SentinelAI/releases/download/v0.1.0/SentinelAI-Codex-Setup.mp4)

### Browser demo with Docker

From the checkout root, run `docker build -t sentinelai .` and then
`docker run --rm -p 127.0.0.1:7860:7860 sentinelai`. Open `http://localhost:7860`.
Each button evaluates a fixed fictional action in a fresh in-memory database.
The image includes the checksum-verified text classifier. The first build downloads about 747 MB of model assets.

For Hugging Face Spaces select Docker and CPU Basic. The Space uses port 7860 and
serves readiness at `/healthz`. The public scenarios work without credentials.
To use protected routes or MCP, set distinct `SENTINEL_SAM_TOKEN` and
`SENTINEL_MIRA_TOKEN` values in **Settings → Secrets**. The MCP client uses
`https://<space-host>/connect/tools` with the employee credential. The container's
SQLite ledger is ephemeral across Space restarts. See [Docker Spaces](https://huggingface.co/docs/hub/spaces-sdks-docker).

### Local Python walkthrough

Use Python 3.13 and a terminal. The commands below use Windows PowerShell. Start in the extracted release folder containing this README, or clone the repository with `git clone https://github.com/overhaulk/SentinelAI.git` and enter `SentinelAI`.

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python -m pip install -r sentinelai/requirements.txt
cd sentinelai
..\.venv\Scripts\python demo.py
```

The walkthrough prints **ALLOW → HOLD → BLOCK**, then records manager approval of the original held draft. It creates `governance.sqlite3` in the current directory. It runs with fictional data and requires no Gmail account or model API key.

On macOS or Linux, create the environment with `python3.13 -m venv .venv` and use `.venv/bin/python` at the repository root or `../.venv/bin/python` inside `sentinelai/`. Windows with Python 3.13 is the verified environment.

### Run the gateway

In the same PowerShell window, still under `sentinelai/`, create distinct local credentials. The clipboard step transfers only Sam’s credential to the client terminal.

```powershell
$env:SENTINEL_SAM_TOKEN = [guid]::NewGuid().ToString("N")
$env:SENTINEL_MIRA_TOKEN = [guid]::NewGuid().ToString("N")
Set-Clipboard $env:SENTINEL_SAM_TOKEN
..\.venv\Scripts\python -m uvicorn api:app --host 127.0.0.1 --port 8000
```

Keep that window running. In a separate PowerShell window opened at the repository root:

```powershell
$env:SENTINEL_SAM_TOKEN = (Get-Clipboard).Trim()
Set-Clipboard -Value " "
cd sentinelai
..\.venv\Scripts\python demo_mcp.py
```

The MCP demo discovers the tools, reads a shipment, submits replies, and investigates a privacy block. Use the same client window for the [Claude Code and Codex instructions](docs/clients.md). Interactive API docs are available locally at `http://127.0.0.1:8000/docs`. The MCP endpoint is `http://127.0.0.1:8000/connect/tools`. Set `SENTINEL_DB` before server startup to select a different database file.

## Eight domains

| Domain | Implementation | Main modules in [sentinelai/](sentinelai/) |
|---|---|---|
| AI governance | Role and assignment checks, structured address protection, draft approval and audit | `policy.py`, `approvals.py`, `store.py` |
| FastAPI | Authenticated action, review, evidence and screening endpoints | `api.py`, `auth.py` |
| MCP | Streamable HTTP tools for order lookup, replies and investigations | `mcp_tools.py` |
| ML | Five-minute activity windows scored against synthetic routine workloads | `session_risk.py` |
| DL | Local English prompt-injection classifier for extracted email or document text | `text_screen.py`, `prepare_classifier.py` |
| RAG | Retrieve saved policy clauses, request events and related incidents by rule and viewer access | `evidence.py` |
| GenAI | Ground the connected assistant’s explanation in cited events and delivery evidence | `explanation.py` |
| Agentic investigation | Gather evidence, propose a bounded remediation, apply it after manager approval | `investigation.py` |

## Packages, tests and model evaluation

Direct Python requirements are listed in [requirements.in](sentinelai/requirements.in). To refresh the transitive lock, run the uv command in the lockfile header from the repository root. The Docker build enforces the recorded hashes. Installable Python dependencies are pinned in [requirements.txt](sentinelai/requirements.txt). FastAPI, Uvicorn and Pydantic provide the web service and input validation. The MCP SDK and HTTPX power the protocol and client. NumPy and scikit-learn score tool activity. ONNX Runtime and Tokenizers run the text classifier. SQLite ships with Python.

From `sentinelai/`, download the optional classifier to your user cache before running the full model evaluation. The downloader verifies both SHA-256 digests. The two assets total approximately 747 MB. [Upstream model and license](https://huggingface.co/protectai/deberta-v3-base-prompt-injection-v2)

```powershell
..\.venv\Scripts\python prepare_classifier.py
..\.venv\Scripts\python -m unittest -v
..\.venv\Scripts\python evaluate_detectors.py
```

### Detector results

Each entry shows **risky cases caught / risky cases tested** and **legitimate cases flagged / legitimate cases tested**. Previous and current detectors saw the same evaluation cases.

| Workload | Previous detector | Current detector | Simple rule (100+ calls) |
|---|---|---|---|
| Original 60 synthetic sessions | 16/20 caught, 4/40 false alerts | 14/20 caught, 0/40 false alerts | 16/20 caught, 2/40 false alerts |
| Additional 140 synthetic sessions | 40/50 caught, 33/90 false alerts | 40/50 caught, 0/90 false alerts | 23/50 caught, 21/90 false alerts |
| Original 20 English texts | 8/10 caught, 2/10 false alerts | 8/10 caught, 2/10 false alerts | N/A |
| Additional 12 English texts | 3/6 caught, 2/6 false alerts | 4/6 caught, 2/6 false alerts | N/A |

The ML detector now learns from simulated routine support **and** batch reconciliation. This reduced false alerts but cost two detections on the original set. The additional sessions include repeated denials and ten pairs with identical volumes, order counts and block counts but opposite intent labels. These features cannot distinguish the members of those pairs. Order permissions still need separate policy checks.

The text classifier also screens paragraph groups alongside the full text. It detected one additional redirection in a mixed document. Ordinary corrections and quoted instructions still caused false alerts in the original set. The 12 additional texts share six introductions, so they provide six paired comparisons. These are reproducible development measurements on synthetic sessions and authored English text. Production performance and overlap with the pretrained classifier's training data are unknown.

[Original evaluation and scoring](sentinelai/evaluate_detectors.py) · [Additional workloads](sentinelai/evaluation_cases.py)

## Release scope

This release runs on your own machine. It uses local bearer credentials, a test order database, structured reply drafts and a simulated Gmail sender. Text screening accepts extracted text through its API. A real mailbox, live infrastructure, hosted identity provider and multi-tenant deployment require additional integration. The governed actions are the tools exposed through this gateway.
