"""MCP server (stdio, JSON-RPC 2.0) exposing every Arcloop CAD tool plus the
`agent` meta-tool (full orchestrator turn). Zero dependencies.

Register in an MCP client, e.g. Claude Desktop config:
  {"mcpServers": {"arcloop-cad": {"command": "python", "args": ["-m", "arcloop_cad.mcp_server"]}}}
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from .orchestrator.agent import CADAgent
from .tools.envelope import registry

PROTOCOL = "2025-06-18"


def _tools() -> list[dict]:
    out = [{"name": t.name, "description": f"[{t.category}] {t.description}", "inputSchema": t.args_model.model_json_schema()}
           for t in registry.tools.values()]
    out.append({"name": "agent", "description": "Run a full Arcloop CAD agent turn (router → workflow → tools → verifier) "
                "for a natural-language request or CAD command.",
                "inputSchema": {"type": "object", "properties": {"message": {"type": "string"}}, "required": ["message"]}})
    return out


def main() -> None:
    agent = CADAgent(Path(os.environ.get("ARCLOOP_WORKDIR", Path.home() / "ArcloopCAD")) / "mcp_out")
    for line in sys.stdin:
        if not line.strip():
            continue
        req = json.loads(line)
        rid, method, params = req.get("id"), req.get("method"), req.get("params", {})
        if rid is None:          # notification
            continue
        try:
            if method == "initialize":
                res = {"protocolVersion": PROTOCOL, "capabilities": {"tools": {}},
                       "serverInfo": {"name": "arcloop-cad", "version": "0.1.0"},
                       "instructions": "Arcloop CAD tools. See docs/ORCHESTRATOR_CONTEXT.md for the layer contract."}
            elif method == "tools/list":
                res = {"tools": _tools()}
            elif method == "tools/call":
                name, args = params["name"], params.get("arguments", {})
                if name == "agent":
                    t = agent.handle(args["message"])
                    payload = {"answer": t.answer, "verification": t.verification, "artifacts": t.artifacts}
                    res = {"content": [{"type": "text", "text": json.dumps(payload, default=str)}], "isError": False}
                else:
                    r = registry.invoke(agent.ctx, name, args)
                    res = {"content": [{"type": "text", "text": r.model_dump_json()}], "isError": not r.ok}
            elif method == "ping":
                res = {}
            else:
                raise KeyError(f"method not found: {method}")
            out = {"jsonrpc": "2.0", "id": rid, "result": res}
        except Exception as e:  # noqa: BLE001
            out = {"jsonrpc": "2.0", "id": rid, "error": {"code": -32601 if isinstance(e, KeyError) else -32603, "message": str(e)}}
        sys.stdout.write(json.dumps(out, default=str) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
