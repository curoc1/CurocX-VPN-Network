"""CurocX SocketView — CLI & JSON-RPC 2.0 Stdio MCP Server.

Usage:
    python cli.py list [--proto tcp|udp|v4|v6] [--state ESTABLISHED] [--search python] [--json]
    python cli.py process <pid> [--json]
    python cli.py summary [--json]
    python cli.py export-csv <path.csv> [--proto ...] [--state ...] [--search ...]
    python cli.py whois <ip> [--json]
    python cli.py --mcp
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any, Dict, List, Optional, Sequence

if __package__:
    from .core import (
    SocketEndpoint,
    SocketViewEngine,
    format_age,
    format_bytes,
    format_timestamp,
)
else:
    from core import (
    SocketEndpoint,
    SocketViewEngine,
    format_age,
    format_bytes,
    format_timestamp,
)

# ---------------------------------------------------------------------------
# MCP Server (JSON-RPC 2.0 over stdio)
# ---------------------------------------------------------------------------

MCP_PROTOCOL_VERSION = "2024-11-05"

MCP_TOOLS: List[Dict[str, Any]] = [
    {
        "name": "list_connections",
        "description": (
            "List real-time Windows TCP/UDP sockets from iphlpapi.dll with owning PID, "
            "process name, state, local/remote addresses and ports, service name, and exe path."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "protocols": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Filter by protocol tokens: TCPv4, TCPv6, UDPv4, UDPv6, tcp, udp, v4, v6.",
                },
                "states": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Filter by TCP states: ESTABLISHED, LISTEN, TIME_WAIT, CLOSE_WAIT, SYN_SENT, etc.",
                },
                "search": {
                    "type": "string",
                    "description": "Case-insensitive substring filter across process, PID, IP, port, service, exe path.",
                },
                "pid": {
                    "type": "integer",
                    "description": "Optional exact owning PID filter.",
                },
                "show_unconnected": {
                    "type": "boolean",
                    "default": True,
                    "description": "Include LISTEN and UDP endpoints (default true).",
                },
                "resolve_addresses": {
                    "type": "boolean",
                    "default": False,
                    "description": "Enable cached reverse DNS lookup.",
                },
                "limit": {
                    "type": "integer",
                    "default": 200,
                    "description": "Maximum number of connections to return (default 200).",
                },
            },
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False},
    },
    {
        "name": "get_process_details",
        "description": (
            "Inspect a real Windows process by PID: executable path, command line, username, "
            "parent PID, CPU %, memory MB, thread count, creation time, open files, active sockets, and loaded DLLs."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "pid": {
                    "type": "integer",
                    "description": "Target Windows Process ID (PID).",
                }
            },
            "required": ["pid"],
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False},
    },
    {
        "name": "connection_summary",
        "description": (
            "Return exact real-time endpoint counts broken down by protocol (TCPv4/TCPv6/UDPv4/UDPv6), "
            "TCP state (ESTABLISHED/LISTEN/TIME_WAIT/CLOSE_WAIT/SYN_SENT), unique processes, and elevation status."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {},
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False},
    },
    {
        "name": "close_tcp_connection",
        "description": (
            "Close an active IPv4 TCP connection via Windows SetTcpEntry(DELETE_TCB). "
            "Requires explicit approval (approved=true) and Administrator privileges."
        ),
        "requires_approval": True,
        "inputSchema": {
            "type": "object",
            "properties": {
                "local_addr": {"type": "string", "description": "Local IPv4 address."},
                "local_port": {"type": "integer", "description": "Local TCP port."},
                "remote_addr": {"type": "string", "description": "Remote IPv4 address."},
                "remote_port": {"type": "integer", "description": "Remote TCP port."},
                "approved": {
                    "type": "boolean",
                    "default": False,
                    "description": "Must be true to confirm closing the live TCP connection.",
                },
            },
            "required": ["local_addr", "local_port", "remote_addr", "remote_port"],
        },
        "annotations": {
            "readOnlyHint": False,
            "destructiveHint": True,
            "requiresApproval": True,
        },
    },
    {
        "name": "terminate_process",
        "description": (
            "Terminate a running Windows process by PID via psutil. "
            "Requires explicit approval (approved=true). Protected kernel PIDs (0, 4) are refused."
        ),
        "requires_approval": True,
        "inputSchema": {
            "type": "object",
            "properties": {
                "pid": {"type": "integer", "description": "Target Process ID to terminate."},
                "force": {
                    "type": "boolean",
                    "default": False,
                    "description": "If true, use kill() instead of graceful terminate().",
                },
                "approved": {
                    "type": "boolean",
                    "default": False,
                    "description": "Must be true to confirm terminating the process.",
                },
            },
            "required": ["pid"],
        },
        "annotations": {
            "readOnlyHint": False,
            "destructiveHint": True,
            "requiresApproval": True,
        },
    },
]


class SocketViewMCPServer:
    """JSON-RPC 2.0 MCP Server for CurocX SocketView."""

    def __init__(self, engine: Optional[SocketViewEngine] = None) -> None:
        self.engine = engine or SocketViewEngine()

    def handle_request(self, req: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        if not isinstance(req, dict):
            return self._error(None, -32600, "Invalid Request")

        req_id = req.get("id")
        method = req.get("method")
        params = req.get("params") or {}

        # Notifications have no id and expect no response
        if method == "notifications/initialized":
            return None

        if method == "initialize":
            return self._ok(
                req_id,
                {
                    "protocolVersion": MCP_PROTOCOL_VERSION,
                    "capabilities": {"tools": {}},
                    "serverInfo": {
                        "name": "curocx-socketview",
                        "version": self.engine.VERSION,
                    },
                },
            )

        if method == "ping":
            return self._ok(req_id, {})

        if method == "tools/list":
            return self._ok(req_id, {"tools": MCP_TOOLS})

        if method == "tools/call":
            tool_name = params.get("name")
            arguments = params.get("arguments") or {}
            if not isinstance(tool_name, str):
                return self._error(req_id, -32602, "Missing tool name")
            return self._call_tool(req_id, tool_name, arguments)

        if req_id is None:
            return None
        return self._error(req_id, -32601, f"Method not found: {method}")

    def _call_tool(
        self, req_id: Any, name: str, args: Dict[str, Any]
    ) -> Dict[str, Any]:
        try:
            if name == "list_connections":
                self.engine.resolve_addresses = bool(args.get("resolve_addresses", False))
                eps = self.engine.list_connections(
                    protocols=args.get("protocols"),
                    states=args.get("states"),
                    search=str(args.get("search", "")),
                    show_unconnected=bool(args.get("show_unconnected", True)),
                    pid=args.get("pid"),
                    refresh=True,
                )
                limit = int(args.get("limit", 200))
                total = len(eps)
                sliced = eps[: max(0, limit)] if limit > 0 else eps
                payload = {
                    "total_matched": total,
                    "returned": len(sliced),
                    "is_admin": self.engine.is_admin(),
                    "connections": [e.to_dict() for e in sliced],
                }
                return self._tool_result(req_id, payload)

            if name == "get_process_details":
                if "pid" not in args:
                    return self._tool_result(req_id, {"error": "Missing required argument: pid"}, is_error=True)
                details = self.engine.process_details(int(args["pid"]), refresh=True)
                return self._tool_result(req_id, details.to_dict(), is_error=bool(details.error and not details.name))

            if name == "connection_summary":
                summary = self.engine.summary(refresh=True)
                return self._tool_result(req_id, summary.to_dict())

            if name == "close_tcp_connection":
                if not args.get("approved", False):
                    return self._tool_result(
                        req_id,
                        {
                            "ok": False,
                            "requires_approval": True,
                            "error": (
                                "Action 'close_tcp_connection' requires explicit approval. "
                                "Re-invoke with approved=true after user confirmation."
                            ),
                        },
                        is_error=True,
                    )
                res = self.engine.close_connection(
                    local_addr=str(args["local_addr"]),
                    local_port=int(args["local_port"]),
                    remote_addr=str(args["remote_addr"]),
                    remote_port=int(args["remote_port"]),
                )
                return self._tool_result(req_id, res, is_error=not res.get("ok", False))

            if name == "terminate_process":
                if not args.get("approved", False):
                    return self._tool_result(
                        req_id,
                        {
                            "ok": False,
                            "requires_approval": True,
                            "error": (
                                "Action 'terminate_process' requires explicit approval. "
                                "Re-invoke with approved=true after user confirmation."
                            ),
                        },
                        is_error=True,
                    )
                res = self.engine.terminate_process(
                    pid=int(args["pid"]),
                    force=bool(args.get("force", False)),
                )
                return self._tool_result(req_id, res, is_error=not res.get("ok", False))

            return self._error(req_id, -32602, f"Unknown tool: {name}")
        except Exception as exc:
            return self._tool_result(req_id, {"error": str(exc)}, is_error=True)

    @staticmethod
    def _ok(req_id: Any, result: Dict[str, Any]) -> Dict[str, Any]:
        return {"jsonrpc": "2.0", "id": req_id, "result": result}

    @staticmethod
    def _error(req_id: Any, code: int, message: str) -> Dict[str, Any]:
        return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}

    @staticmethod
    def _tool_result(req_id: Any, payload: Dict[str, Any], is_error: bool = False) -> Dict[str, Any]:
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False)}],
                "isError": is_error,
            },
        }

    def serve_stdio(self) -> int:
        """Run JSON-RPC 2.0 NDJSON loop on stdin/stdout."""
        for raw_line in sys.stdin:
            line = raw_line.strip()
            if not line:
                continue
            try:
                req = json.loads(line)
            except json.JSONDecodeError as exc:
                resp = self._error(None, -32700, f"Parse error: {exc}")
                sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
                sys.stdout.flush()
                continue
            resp = self.handle_request(req)
            if resp is not None:
                sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
                sys.stdout.flush()
        return 0


# ---------------------------------------------------------------------------
# CLI Formatters & Commands
# ---------------------------------------------------------------------------


def _print_endpoints_table(endpoints: Sequence[SocketEndpoint], resolve: bool = False) -> None:
    header = (
        f"{'PROCESS':<22} {'PID':>6} {'PROTO':<6} {'STATE':<12} "
        f"{'LOCAL':<26} {'REMOTE':<26} {'SERVICE':<12} {'AGE':>8}"
    )
    print(header)
    print("-" * len(header))
    for ep in endpoints:
        l_ip = ep.local_host if (resolve and ep.local_host) else ep.local_addr
        r_ip = ep.remote_host if (resolve and ep.remote_host) else ep.remote_addr
        local_s = f"{l_ip}:{ep.local_port}"
        remote_s = f"{r_ip}:{ep.remote_port}" if ep.remote_port else r_ip
        print(
            f"{ep.process_name[:21]:<22} {ep.pid:>6} {ep.protocol:<6} {(ep.state or '—'):<12} "
            f"{local_s[:25]:<26} {remote_s[:25]:<26} {(ep.service_name or '—')[:11]:<12} "
            f"{format_age(ep.age_seconds):>8}"
        )


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="curocx-socketview",
        description="CurocX SocketView — Real-time Windows TCP/UDP Connection & Process Inspector CLI + MCP",
    )
    parser.add_argument(
        "--mcp",
        action="store_true",
        help="Start JSON-RPC 2.0 MCP server over stdio.",
    )
    sub = parser.add_subparsers(dest="command")

    p_list = sub.add_parser("list", help="List active TCP/UDP sockets.")
    p_list.add_argument(
        "--proto",
        action="append",
        help="Protocol filter (tcp, udp, v4, v6, tcpv4, tcpv6, udpv4, udpv6). Can be repeated.",
    )
    p_list.add_argument(
        "--state",
        action="append",
        help="TCP state filter (ESTABLISHED, LISTEN, TIME_WAIT, CLOSE_WAIT, SYN_SENT, ...). Can be repeated.",
    )
    p_list.add_argument("--search", default="", help="Substring search filter.")
    p_list.add_argument("--pid", type=int, default=None, help="Filter by exact PID.")
    p_list.add_argument("--hide-unconnected", action="store_true", help="Hide LISTEN and UDP endpoints.")
    p_list.add_argument("--resolve", action="store_true", help="Enable reverse DNS resolution.")
    p_list.add_argument("--limit", type=int, default=0, help="Limit rows displayed (0 = all).")
    p_list.add_argument("--json", action="store_true", help="Output JSON.")

    p_proc = sub.add_parser("process", help="Inspect detailed information for a PID.")
    p_proc.add_argument("pid", type=int, help="Target Process ID.")
    p_proc.add_argument("--json", action="store_true", help="Output JSON.")

    p_sum = sub.add_parser("summary", help="Show live endpoint & state summary counts.")
    p_sum.add_argument("--json", action="store_true", help="Output JSON.")

    p_csv = sub.add_parser("export-csv", help="Export live (or filtered) connections to CSV.")
    p_csv.add_argument("output", help="Destination CSV file path.")
    p_csv.add_argument("--proto", action="append", help="Protocol filter.")
    p_csv.add_argument("--state", action="append", help="State filter.")
    p_csv.add_argument("--search", default="", help="Search filter.")
    p_csv.add_argument("--pid", type=int, default=None, help="PID filter.")
    p_csv.add_argument("--resolve", action="store_true", help="Enable reverse DNS.")

    p_whois = sub.add_parser("whois", help="Run real reverse DNS & WHOIS lookup on an IP.")
    p_whois.add_argument("ip", help="Target IPv4 or IPv6 address.")
    p_whois.add_argument("--json", action="store_true", help="Output JSON.")

    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    engine = SocketViewEngine()
    try:
        if args.mcp:
            server = SocketViewMCPServer(engine)
            return server.serve_stdio()

        if args.command == "list":
            engine.resolve_addresses = bool(args.resolve)
            eps = engine.list_connections(
                protocols=args.proto,
                states=args.state,
                search=args.search,
                show_unconnected=not args.hide_unconnected,
                pid=args.pid,
                refresh=True,
            )
            if args.limit and args.limit > 0:
                eps = eps[: args.limit]
            if args.json:
                print(json.dumps([e.to_dict() for e in eps], indent=2, ensure_ascii=False))
            else:
                _print_endpoints_table(eps, resolve=args.resolve)
                print(f"\nTotal displayed: {len(eps)} | Admin: {'Yes' if engine.is_admin() else 'No'}")
            return 0

        if args.command == "process":
            details = engine.process_details(args.pid, refresh=True)
            if args.json:
                print(json.dumps(details.to_dict(), indent=2, ensure_ascii=False))
            else:
                print(f"Process     : {details.name} (PID {details.pid})")
                print(f"Status      : {details.status or '—'}")
                print(f"Exe Path    : {details.exe or '—'}")
                print(f"Command Line: {' '.join(details.cmdline) if details.cmdline else '—'}")
                print(f"User        : {details.username or '—'}")
                print(f"Parent      : {details.parent_name or '—'} (PPID {details.ppid if details.ppid is not None else '—'})")
                print(f"CPU %       : {f'{details.cpu_percent:.2f}%' if details.cpu_percent is not None else '—'}")
                print(
                    f"Memory      : RSS {f'{details.memory_rss_mb:.2f} MB' if details.memory_rss_mb is not None else '—'} | "
                    f"VMS {f'{details.memory_vms_mb:.2f} MB' if details.memory_vms_mb is not None else '—'}"
                )
                print(f"Threads     : {details.num_threads if details.num_threads is not None else '—'}")
                print(f"Created     : {details.create_time_str}")
                print(f"Connections : {len(details.connections)}")
                print(f"Loaded DLLs : {len(details.modules)}")
                if details.error:
                    print(f"Note        : {details.error}")
            return 0

        if args.command == "summary":
            s = engine.summary(refresh=True)
            if args.json:
                print(json.dumps(s.to_dict(), indent=2, ensure_ascii=False))
            else:
                print(
                    f"Endpoints: {s.total_endpoints} | Established: {s.established} | "
                    f"Listening: {s.listening} | Time Wait: {s.time_wait} | "
                    f"Close Wait: {s.close_wait} | SYN Sent: {s.syn_sent}"
                )
                print(
                    f"Protocols: TCPv4={s.tcp_v4}, TCPv6={s.tcp_v6}, "
                    f"UDPv4={s.udp_v4}, UDPv6={s.udp_v6} | "
                    f"Processes: {s.unique_processes} | Admin: {'Yes' if s.is_admin else 'No'}"
                )
            return 0

        if args.command == "export-csv":
            engine.resolve_addresses = bool(args.resolve)
            eps = engine.list_connections(
                protocols=args.proto,
                states=args.state,
                search=args.search,
                pid=args.pid,
                refresh=True,
            )
            out_path = engine.export_csv(args.output, endpoints=eps)
            print(f"Exported {len(eps)} endpoints to {out_path}")
            return 0

        if args.command == "whois":
            info = engine.whois_dns(args.ip)
            if args.json:
                print(json.dumps(info, indent=2, ensure_ascii=False))
            else:
                print(f"IP          : {info['ip']} (IPv{info['version'] or '?'}, {info['scope']})")
                print(f"Reverse DNS : {info['reverse_dns']}")
                if info.get("whois_server"):
                    print(f"WHOIS Server: {info['whois_server']}")
                if info.get("error"):
                    print(f"Error       : {info['error']}")
                if info.get("whois_text"):
                    print("\n" + info["whois_text"])
            return 0

        parser.print_help()
        return 0
    finally:
        engine.shutdown()


if __name__ == "__main__":
    raise SystemExit(main())
