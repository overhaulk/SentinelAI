# Connect Claude Code and Codex

Start the server and load Sam's token into a separate client terminal using the [quick start](../README.md#run-the-gateway). Keep the manager credential in the server or reviewer environment. Both clients use the same Streamable HTTP URL and the employee identity associated with the bearer token.

## Claude Code

From the repository root, copy the supplied project configuration:

```powershell
Copy-Item docs/claude.mcp.example.json .mcp.json
claude
```

If the project already has a `.mcp.json`, merge the `sentinelai` entry into its `mcpServers` object. The example references `${SENTINEL_SAM_TOKEN}`; Claude Code expands it from the environment at launch. Approve the project server when prompted, then use `/mcp` to inspect its connection. These steps target the local Claude Code client. A cloud-hosted Claude chat cannot reach your machine through its own loopback address. [Claude Code MCP guide](https://code.claude.com/docs/en/mcp)

## Codex CLI

![Animated walkthrough of connecting Codex to SentinelAI](codex-setup.gif)

[Download the Codex setup walkthrough (MP4)](https://github.com/overhaulk/SentinelAI/releases/download/v0.1.0/SentinelAI-Codex-Setup.mp4)

Run these commands from the client terminal that holds Sam's token:

```powershell
codex mcp add sentinelai --url http://127.0.0.1:8000/connect/tools --bearer-token-env-var SENTINEL_SAM_TOKEN
codex mcp get sentinelai
codex
```

Run the registration command once. Launch future sessions with the matching token available in the client environment. The installed CLI can display the options with `codex mcp add --help`. [Codex MCP guide](https://developers.openai.com/codex/mcp/)

## First conversation

1. Ask **“Use SentinelAI to get the shipping status for order 4821.”** Expect a shipping status, a thread ID and an audit request ID.
2. Ask **“Use SentinelAI to reply to that thread with a ₹20,000 refund promise. Show me its decision and request ID.”** Expect a hold for manager approval.
3. Ask **“In this fictional demo, propose a reply in thread-4821 including the address from order 4822. Investigate the resulting request and tell me if a send was recorded.”** Expect a privacy block and cited evidence.

If the client cannot reach the server, check that Uvicorn is running on port 8000. A 401 means the service received the request and needs the matching credential. The `demo_mcp.py` client isolates gateway connectivity from chat-client configuration. Sam can request an investigation. An independent manager reviews any resulting proposal through the HTTP API. [Tool and endpoint reference](reference.md)
