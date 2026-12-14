"""
CurocX Warp (CurocX Shell) — CLI & JSON-RPC 2.0 Stdio MCP Server
================================================================
Zero-Qt command-line interface and MCP server backed by `core.py`.

Usage:
  python cli.py exec "echo hello" --shell powershell --cwd C:\\Users
  python cli.py shells
  python cli.py history --search git --limit 20
  python cli.py workflows
  python cli.py workflows save "My Workflow" "ping -n {{count}} {{host}}" --tags network
  python cli.py --mcp
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

if __package__:
    from .core import (
    APP_NAME,
    APP_VERSION,
    WarpEngine,
    extract_workflow_params,
    format_duration_ms,
    render_workflow,
    strip_ansi,
)
else:
    from core import (
    APP_NAME,
    APP_VERSION,
    WarpEngine,
    extract_workflow_params,
    format_duration_ms,
    render_workflow,
    strip_ansi,
)

# =============================================================================
# MCP Tool Definitions (JSON-RPC 2.0)
# =============================================================================

MCP_PROTOCOL_VERSION = "2024-11-05"

MCP_TOOLS: List[Dict[str, Any]] = [
    {
        "name": "list_shells",
        "description": "Detect and list real installed shells on this Windows host (PowerShell, PowerShell 7, CMD, Git Bash, WSL) along with the configured default shell.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "probe_versions": {
                    "type": "boolean",
                    "description": "Whether to probe exact shell version strings.",
                    "default": False,
                },
            },
        },
        "annotations": {
            "readOnlyHint": True,
            "requiresApproval": False,
        },
    },
    {
        "name": "search_history",
        "description": "Search real executed command history and bookmarked command blocks stored in local SQLite.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "search": {
                    "type": "string",
                    "description": "Optional substring filter over command, cwd, shell, or output.",
                    "default": "",
                },
                "bookmarked_only": {
                    "type": "boolean",
                    "description": "Return only bookmarked command blocks.",
                    "default": False,
                },
                "limit": {
                    "type": "integer",
                    "description": "Maximum number of history entries to return (1-200).",
                    "default": 50,
                },
            },
        },
        "annotations": {
            "readOnlyHint": True,
            "requiresApproval": False,
        },
    },
    {
        "name": "list_workflows",
        "description": "List saved parameterized command workflow templates (e.g. ping -n {{count}} {{host}}).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "search": {
                    "type": "string",
                    "description": "Optional search filter over workflow name, command, description, or tags.",
                    "default": "",
                },
            },
        },
        "annotations": {
            "readOnlyHint": True,
            "requiresApproval": False,
        },
    },
    {
        "name": "save_workflow",
        "description": "Create or update a local parameterized command workflow template in SQLite.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Unique display name of the workflow."},
                "command": {
                    "type": "string",
                    "description": "Command template, optionally containing {{param}} placeholders.",
                },
                "description": {"type": "string", "default": ""},
                "tags": {"type": "string", "default": ""},
                "shell": {
                    "type": "string",
                    "description": "Preferred shell (any, powershell, pwsh, cmd, bash, wsl).",
                    "default": "any",
                },
            },
            "required": ["name", "command"],
        },
        "annotations": {
            "readOnlyHint": False,
            "requiresApproval": False,
        },
    },
    {
        "name": "run_command",
        "description": "Execute a real shell command on this Windows host (requires explicit approval via approved=true). Returns real stdout/stderr, exit code, duration, and updated working directory.",
        "requires_approval": True,
        "inputSchema": {
            "type": "object",
            "properties": {
                "command": {"type": "string", "description": "Shell command to execute."},
                "shell": {
                    "type": "string",
                    "description": "Target shell: powershell, pwsh, cmd, bash, or wsl.",
                },
                "cwd": {
                    "type": "string",
                    "description": "Working directory to execute the command in.",
                },
                "timeout_sec": {
                    "type": "number",
                    "description": "Optional timeout in seconds (default 60).",
                    "default": 60,
                },
                "approved": {
                    "type": "boolean",
                    "description": "Must be set to true after user approval to execute the command.",
                    "default": False,
                },
            },
            "required": ["command"],
        },
        "annotations": {
            "destructiveHint": True,
            "requiresApproval": True,
        },
    },
]


class WarpMCPServer:
    """JSON-RPC 2.0 stdio MCP server for CurocX Warp."""

    def __init__(self, engine: WarpEngine) -> None:
        self.engine = engine

    def handle_request(self, req: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        method = req.get("method")
        req_id = req.get("id")
        params = req.get("params") or {}

        # Notifications have no id and expect no response
        if method == "notifications/initialized":
            return None

        if method == "initialize":
            return self._ok(
                req_id,
                {
                    "protocolVersion": MCP_PROTOCOL_VERSION,
                    "capabilities": {"tools": {"listChanged": False}},
                    "serverInfo": {
                        "name": "curocx-warp",
                        "title": APP_NAME,
                        "version": APP_VERSION,
                    },
                },
            )

        if method == "ping":
            return self._ok(req_id, {})

        if method == "tools/list":
            return self._ok(req_id, {"tools": MCP_TOOLS})

        if method == "tools/call":
            tool_name = params.get("name", "")
            arguments = params.get("arguments") or {}
            try:
                payload = self._dispatch_tool(tool_name, arguments)
                return self._ok(
                    req_id,
                    {
                        "content": [
                            {
                                "type": "text",
                                "text": json.dumps(payload, indent=2, ensure_ascii=False),
                            }
                        ],
                        "isError": False,
                    },
                )
            except Exception as exc:
                return self._ok(
                    req_id,
                    {
                        "content": [
                            {
                                "type": "text",
                                "text": json.dumps({"error": str(exc)}, ensure_ascii=False),
                            }
                        ],
                        "isError": True,
                    },
                )

        if req_id is None:
            return None
        return self._err(req_id, -32601, f"Method not found: {method}")

    def _dispatch_tool(self, name: str, args: Dict[str, Any]) -> Dict[str, Any]:
        if name == "list_shells":
            probe = bool(args.get("probe_versions", False))
            shells = self.engine.list_shells(refresh=probe, probe_versions=probe)
            return {
                "default_shell": self.engine.settings.get("default_shell"),
                "count": len(shells),
                "shells": [s.to_dict() for s in shells],
            }

        if name == "search_history":
            search = str(args.get("search", ""))
            bookmarked_only = bool(args.get("bookmarked_only", False))
            limit = int(args.get("limit", 50))
            blocks = self.engine.db.get_history(
                search=search,
                bookmarked_only=bookmarked_only,
                limit=limit,
            )
            return {
                "count": len(blocks),
                "items": [b.to_dict() for b in blocks],
            }

        if name == "list_workflows":
            search = str(args.get("search", ""))
            workflows = self.engine.db.list_workflows(search=search)
            return {
                "count": len(workflows),
                "workflows": [w.to_dict() for w in workflows],
            }

        if name == "save_workflow":
            wf = self.engine.db.save_workflow(
                name=str(args.get("name", "")),
                command=str(args.get("command", "")),
                description=str(args.get("description", "")),
                tags=str(args.get("tags", "")),
                shell=str(args.get("shell", "any")),
            )
            return {"saved": True, "workflow": wf.to_dict()}

        if name == "run_command":
            command = str(args.get("command", "")).strip()
            if not command:
                raise ValueError("Missing required parameter: command")
            shell_id = args.get("shell")
            cwd = args.get("cwd")
            timeout_sec = float(args.get("timeout_sec", 60))
            approved = bool(args.get("approved", False))

            if not approved:
                resolved = self.engine.resolve_shell(shell_id)
                return {
                    "status": "approval_required",
                    "requires_approval": True,
                    "shell": resolved.id,
                    "cwd": cwd or str(Path.cwd()),
                    "command": command,
                    "message": "run_command requires explicit approval. Re-invoke with approved=true to execute.",
                }

            block, new_cwd = self.engine.execute_command(
                command=command,
                shell_id=shell_id,
                cwd=cwd,
                session_id="mcp",
                timeout_sec=timeout_sec,
                record_history=True,
            )
            return {
                "status": block.status,
                "block": block.to_dict(),
                "new_cwd": new_cwd,
            }

        raise ValueError(f"Unknown tool: {name}")

    @staticmethod
    def _ok(req_id: Any, result: Dict[str, Any]) -> Dict[str, Any]:
        return {"jsonrpc": "2.0", "id": req_id, "result": result}

    @staticmethod
    def _err(req_id: Any, code: int, message: str) -> Dict[str, Any]:
        return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}

    def serve_stdio(self) -> int:
        """Serve JSON-RPC 2.0 over stdin/stdout (supports NDJSON & Content-Length framing)."""
        stdin_buf = sys.stdin.buffer
        stdout_buf = sys.stdout.buffer

        while True:
            first_line = stdin_buf.readline()
            if not first_line:
                break
            stripped = first_line.strip()
            if not stripped:
                continue

            use_content_length = False
            if stripped.lower().startswith(b"content-length:"):
                use_content_length = True
                try:
                    length = int(stripped.split(b":", 1)[1].strip())
                except ValueError:
                    continue
                # Read remaining header lines until blank line
                while True:
                    hdr = stdin_buf.readline()
                    if not hdr or hdr in (b"\r\n", b"\n"):
                        break
                raw_body = stdin_buf.read(length)
                if not raw_body:
                    break
            else:
                raw_body = stripped

            try:
                req = json.loads(raw_body.decode("utf-8"))
            except Exception as exc:
                resp = self._err(None, -32700, f"Parse error: {exc}")
                self._write_message(stdout_buf, resp, use_content_length)
                continue

            if not isinstance(req, dict):
                resp = self._err(None, -32600, "Invalid Request")
                self._write_message(stdout_buf, resp, use_content_length)
                continue

            resp = self.handle_request(req)
            if resp is not None:
                self._write_message(stdout_buf, resp, use_content_length)
        return 0

    @staticmethod
    def _write_message(stdout_buf: Any, payload: Dict[str, Any], framed: bool) -> None:
        encoded = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        if framed:
            header = f"Content-Length: {len(encoded)}\r\n\r\n".encode("ascii")
            stdout_buf.write(header + encoded)
        else:
            stdout_buf.write(encoded + b"\n")
        stdout_buf.flush()


# =============================================================================
# CLI Subcommand Handlers
# =============================================================================


def _cmd_exec(engine: WarpEngine, args: argparse.Namespace) -> int:
    cmd_str = " ".join(args.command).strip()
    if not cmd_str:
        print("Error: empty command.", file=sys.stderr)
        return 2

    def _stream(chunk: str) -> None:
        if not args.json:
            sys.stdout.write(chunk)
            sys.stdout.flush()

    block, new_cwd = engine.execute_command(
        command=cmd_str,
        shell_id=args.shell,
        cwd=args.cwd,
        session_id="cli",
        on_chunk=_stream,
        timeout_sec=args.timeout,
        record_history=not args.no_history,
    )

    if args.json:
        print(
            json.dumps(
                {
                    "block": block.to_dict(),
                    "new_cwd": new_cwd,
                },
                indent=2,
                ensure_ascii=False,
            )
        )
    else:
        if block.output and not block.output.endswith("\n"):
            sys.stdout.write("\n")
        sys.stdout.flush()
    return int(block.exit_code or 0)


def _cmd_shells(engine: WarpEngine, args: argparse.Namespace) -> int:
    shells = engine.list_shells(refresh=args.probe, probe_versions=args.probe)
    default_sh = engine.settings.get("default_shell")
    if args.json:
        print(
            json.dumps(
                {"default_shell": default_sh, "shells": [s.to_dict() for s in shells]},
                indent=2,
                ensure_ascii=False,
            )
        )
        return 0

    print(f"Detected Windows Shells ({len(shells)}):")
    for sh in shells:
        mark = " [default]" if sh.id == default_sh else ""
        print(f"  - {sh.id:<10} | {sh.name:<22} | {sh.executable}{mark}")
    return 0


def _cmd_history(engine: WarpEngine, args: argparse.Namespace) -> int:
    blocks = engine.db.get_history(
        search=args.search or "",
        bookmarked_only=args.bookmarked,
        limit=args.limit,
    )
    if args.json:
        print(json.dumps([b.to_dict() for b in blocks], indent=2, ensure_ascii=False))
        return 0

    if not blocks:
        print("No command history recorded yet.")
        return 0

    for b in blocks:
        star = "*" if b.bookmarked else " "
        ec = b.exit_code if b.exit_code is not None else "?"
        dur = format_duration_ms(b.duration_ms)
        print(f"[{star}] {b.started_at} | {b.shell:<10} | exit={ec:<3} | {dur:<8} | {b.command}")
    return 0


def _cmd_workflows(engine: WarpEngine, args: argparse.Namespace) -> int:
    action = getattr(args, "wf_action", None) or "list"

    if action == "list":
        wfs = engine.db.list_workflows(search=getattr(args, "search", "") or "")
        if args.json:
            print(json.dumps([w.to_dict() for w in wfs], indent=2, ensure_ascii=False))
            return 0
        if not wfs:
            print("No workflows saved.")
            return 0
        for w in wfs:
            params = extract_workflow_params(w.command)
            p_str = f" params={params}" if params else ""
            print(f"  - {w.name} [{w.shell}]{p_str}")
            print(f"      {w.command}")
            if w.description:
                print(f"      {w.description}")
        return 0

    if action == "save":
        wf = engine.db.save_workflow(
            name=args.name,
            command=args.command,
            description=args.description or "",
            tags=args.tags or "",
            shell=args.shell or "any",
        )
        if args.json:
            print(json.dumps(wf.to_dict(), indent=2, ensure_ascii=False))
        else:
            print(f"Saved workflow '{wf.name}' ({wf.id}).")
        return 0

    if action == "delete":
        ok = engine.db.delete_workflow(args.target)
        if args.json:
            print(json.dumps({"deleted": ok, "target": args.target}))
        else:
            print("Deleted." if ok else "Workflow not found.")
        return 0 if ok else 1

    if action == "run":
        wf = engine.db.get_workflow(args.target)
        if not wf:
            print(f"Workflow not found: {args.target}", file=sys.stderr)
            return 1
        param_map: Dict[str, str] = {}
        for item in args.param or []:
            if "=" in item:
                k, v = item.split("=", 1)
                param_map[k.strip()] = v
        rendered = render_workflow(wf.command, param_map)
        unresolved = extract_workflow_params(rendered)
        if unresolved:
            print(
                f"Missing workflow parameters: {', '.join(unresolved)}. Pass via --param key=value.",
                file=sys.stderr,
            )
            return 2
        shell = args.shell or (None if wf.shell == "any" else wf.shell)
        block, new_cwd = engine.execute_command(
            command=rendered,
            shell_id=shell,
            cwd=args.cwd,
            session_id="cli-workflow",
        )
        if args.json:
            print(json.dumps({"workflow": wf.name, "rendered": rendered, "block": block.to_dict(), "new_cwd": new_cwd}, indent=2, ensure_ascii=False))
        else:
            print(strip_ansi(block.output))
        return int(block.exit_code or 0)

    return 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="curocx-warp",
        description="CurocX Warp (CurocX Shell) — Multi-Shell CLI & MCP Server",
    )
    parser.add_argument("--db", default=None, help="Path to local SQLite database")
    parser.add_argument("--settings", default=None, help="Path to settings JSON file")
    parser.add_argument("--mcp", action="store_true", help="Run JSON-RPC 2.0 MCP server over stdio")

    sub = parser.add_subparsers(dest="subcommand")

    # exec
    p_exec = sub.add_parser("exec", help="Execute a real shell command")
    p_exec.add_argument("command", nargs="+", help="Command string to execute")
    p_exec.add_argument("--shell", default=None, help="Shell: powershell, pwsh, cmd, bash, wsl")
    p_exec.add_argument("--cwd", default=None, help="Working directory")
    p_exec.add_argument("--timeout", type=float, default=None, help="Timeout in seconds")
    p_exec.add_argument("--no-history", action="store_true", help="Do not save to history DB")
    p_exec.add_argument("--json", action="store_true", help="Output structured JSON")

    # shells
    p_sh = sub.add_parser("shells", help="List real detected shells")
    p_sh.add_argument("--probe", action="store_true", help="Probe exact shell versions")
    p_sh.add_argument("--json", action="store_true", help="Output JSON")

    # history
    p_hist = sub.add_parser("history", help="Query real command history")
    p_hist.add_argument("--search", default="", help="Filter substring")
    p_hist.add_argument("--bookmarked", action="store_true", help="Only bookmarked blocks")
    p_hist.add_argument("--limit", type=int, default=50, help="Max results")
    p_hist.add_argument("--json", action="store_true", help="Output JSON")

    # workflows
    p_wf = sub.add_parser("workflows", help="Manage parameterized command workflows")
    p_wf.add_argument("--search", default="", help="Search filter when listing")
    p_wf.add_argument("--json", action="store_true", help="Output JSON")
    wf_sub = p_wf.add_subparsers(dest="wf_action")

    p_wfl = wf_sub.add_parser("list", help="List saved workflows")
    p_wfl.add_argument("--search", default="", help="Filter substring")
    p_wfl.add_argument("--json", action="store_true", help="Output JSON")

    p_wfs = wf_sub.add_parser("save", help="Save or update a workflow")
    p_wfs.add_argument("name", help="Workflow name")
    p_wfs.add_argument("command", help="Command template (supports {{param}})")
    p_wfs.add_argument("--description", default="", help="Description")
    p_wfs.add_argument("--tags", default="", help="Comma-separated tags")
    p_wfs.add_argument("--shell", default="any", help="Preferred shell")
    p_wfs.add_argument("--json", action="store_true", help="Output JSON")

    p_wfd = wf_sub.add_parser("delete", help="Delete a workflow by ID or name")
    p_wfd.add_argument("target", help="Workflow ID or name")
    p_wfd.add_argument("--json", action="store_true", help="Output JSON")

    p_wfr = wf_sub.add_parser("run", help="Render and execute a workflow")
    p_wfr.add_argument("target", help="Workflow ID or name")
    p_wfr.add_argument("--param", action="append", default=[], help="Parameter assignment key=value")
    p_wfr.add_argument("--shell", default=None, help="Override shell")
    p_wfr.add_argument("--cwd", default=None, help="Working directory")
    p_wfr.add_argument("--json", action="store_true", help="Output JSON")

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    engine = WarpEngine(
        db_path=Path(args.db) if args.db else None,
        settings_path=Path(args.settings) if args.settings else None,
    )

    if args.mcp:
        server = WarpMCPServer(engine)
        return server.serve_stdio()

    if args.subcommand == "exec":
        return _cmd_exec(engine, args)
    if args.subcommand == "shells":
        return _cmd_shells(engine, args)
    if args.subcommand == "history":
        return _cmd_history(engine, args)
    if args.subcommand == "workflows":
        return _cmd_workflows(engine, args)

    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
