"""
CurocX RoutePulse (PingPlotter) — CLI & JSON-RPC 2.0 MCP Server
================================================================
Usage:
    python cli.py trace <target> [--count 5] [--interval 1.0] [--max-hops 30] [--json]
    python cli.py ping <target> [--count 4] [--interval 1.0] [--timeout 2000] [--json]
    python cli.py sessions [--json]
    python cli.py export-csv <session_id> --output trace.csv
    python cli.py --mcp
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime
from typing import Any, Dict, List, Optional

if __package__:
    from .core import (
    AlertRule,
    ICMP_STATUS_NAMES,
    RoutePulseManager,
    compute_hop_statistics,
)
else:
    from core import (
    AlertRule,
    ICMP_STATUS_NAMES,
    RoutePulseManager,
    compute_hop_statistics,
)


# ---------------------------------------------------------------------------
# Pretty Table Helpers
# ---------------------------------------------------------------------------


def _fmt_ms(val: Optional[float]) -> str:
    return f"{val:.2f}" if val is not None else "-"


def _print_hop_table(result: Dict[str, Any]) -> None:
    print(
        f"\nCurocX RoutePulse Trace -> {result['target']} ({result['dest_ip']}) "
        f"[Session: {result['session_id']}, Rounds: {result['rounds']}]"
    )
    header = (
        f"{'Hop':>3}  {'Sent':>4}  {'PL%':>6}  {'IP':<16}  "
        f"{'Cur':>7}  {'Avg':>7}  {'Min':>7}  {'Max':>7}  {'Jit':>6}  Hostname"
    )
    print(header)
    print("-" * len(header) + "--------------------")
    for h in result["hops"]:
        print(
            f"{h['hop']:>3}  {h['sent']:>4}  {h['loss_pct']:>5.1f}%  "
            f"{h['ip']:<16}  {_fmt_ms(h['cur_ms']):>7}  {_fmt_ms(h['avg_ms']):>7}  "
            f"{_fmt_ms(h['min_ms']):>7}  {_fmt_ms(h['max_ms']):>7}  "
            f"{_fmt_ms(h['jitter_ms']):>6}  {h['hostname']}"
        )


# ---------------------------------------------------------------------------
# CLI Subcommand Handlers
# ---------------------------------------------------------------------------


def cmd_trace(args: argparse.Namespace, mgr: RoutePulseManager) -> int:
    result = mgr.single_traceroute(
        target=args.target,
        rounds=args.count,
        interval_sec=args.interval,
        max_hops=args.max_hops,
        timeout_ms=args.timeout,
        persist=not args.no_save,
    )
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        _print_hop_table(result)
    return 0


def cmd_ping(args: argparse.Namespace, mgr: RoutePulseManager) -> int:
    dest_ip, label = mgr.engine.resolve_target(args.target)
    samples = []
    if not args.json:
        print(f"CurocX RoutePulse Ping -> {label} ({dest_ip}) [bytes={args.size}]")
    for seq in range(1, args.count + 1):
        s = mgr.engine.ping_once(
            dest_ip=dest_ip,
            ttl=args.ttl,
            timeout_ms=args.timeout,
            packet_size=args.size,
            seq=seq,
        )
        samples.append(s)
        if not args.json:
            if s.lost:
                st = ICMP_STATUS_NAMES.get(s.status, str(s.status))
                print(f"  seq={seq}  Request timed out ({st})")
            else:
                print(f"  seq={seq}  reply from {s.ip}: time={s.rtt_ms:.2f} ms  status=OK")
        if seq < args.count and args.interval > 0:
            time.sleep(args.interval)

    stats = compute_hop_statistics(1, samples)
    payload = {
        "target": label,
        "dest_ip": dest_ip,
        "stats": stats.to_dict(),
        "samples": [s.to_dict() for s in samples],
    }
    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        print(
            f"\n--- {label} ping statistics ---\n"
            f"Sent={stats.sent}, Received={stats.received}, Lost={stats.lost} ({stats.loss_pct:.1f}% loss)\n"
            f"RTT ms: Min={_fmt_ms(stats.min_ms)}  Avg={_fmt_ms(stats.avg_ms)}  "
            f"Max={_fmt_ms(stats.max_ms)}  Jitter={_fmt_ms(stats.jitter_ms)}"
        )
    return 0


def cmd_sessions(args: argparse.Namespace, mgr: RoutePulseManager) -> int:
    rows = mgr.storage.list_sessions(limit=args.limit)
    if args.json:
        print(json.dumps({"sessions": rows}, indent=2))
        return 0
    if not rows:
        print("No saved sessions in database.")
        return 0
    print(f"{'Session ID':<14} {'Target':<22} {'Dest IP':<16} {'Rounds':>6} {'Samples':>8}  Updated")
    print("-" * 88)
    for r in rows:
        ts = datetime.fromtimestamp(r["updated_at"]).strftime("%Y-%m-%d %H:%M:%S")
        print(
            f"{r['session_id']:<14} {r['target']:<22} {r['dest_ip']:<16} "
            f"{r['total_rounds']:>6} {r['sample_count']:>8}  {ts}"
        )
    return 0


def cmd_export_csv(args: argparse.Namespace, mgr: RoutePulseManager) -> int:
    out_path = mgr.export_session_csv(args.session_id, args.output, focus=args.focus)
    if args.json:
        print(json.dumps({"exported": out_path, "session_id": args.session_id}, indent=2))
    else:
        print(f"Exported CSV: {out_path}")
    return 0


# ---------------------------------------------------------------------------
# MCP JSON-RPC 2.0 Stdio Server
# ---------------------------------------------------------------------------

MCP_TOOLS: List[Dict[str, Any]] = [
    {
        "name": "start_trace",
        "description": (
            "Start a continuous real-time multi-hop ICMP traceroute session for a target "
            "(hostname or IPv4). Runs an immediate first round and continues in background."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "target": {"type": "string", "description": "Hostname or IPv4 address (e.g. 1.1.1.1)"},
                "interval_sec": {"type": "number", "default": 2.5, "description": "Seconds between rounds"},
            },
            "required": ["target"],
        },
    },
    {
        "name": "single_traceroute",
        "description": (
            "Execute 1..N synchronous real Windows ICMP multi-hop traceroute rounds and return "
            "per-hop latency, jitter, packet loss, and reverse DNS hostnames."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "target": {"type": "string", "description": "Hostname or IPv4 address"},
                "rounds": {"type": "integer", "default": 1, "minimum": 1, "maximum": 20},
                "interval_sec": {"type": "number", "default": 0.5},
                "max_hops": {"type": "integer", "default": 30, "minimum": 1, "maximum": 64},
                "timeout_ms": {"type": "integer", "default": 2000},
            },
            "required": ["target"],
        },
    },
    {
        "name": "get_stats",
        "description": (
            "Retrieve current rolling per-hop statistics (sent, loss%, cur/avg/min/max ms, jitter) "
            "for an active or saved session."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "session_id": {"type": "string", "description": "Session ID (optional if target given)"},
                "target": {"type": "string", "description": "Target name or IP to look up"},
                "focus": {"type": "string", "default": "all", "description": "Focus window: all, 10, 60, 300, 10m"},
            },
        },
    },
    {
        "name": "list_alerts",
        "description": "List configured alert rules and recent triggered alert events.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "events_limit": {"type": "integer", "default": 50},
            },
        },
    },
    {
        "name": "add_alert",
        "description": (
            "Create and persist a real alert rule triggering on latency_ms, packet_loss_pct, or jitter_ms."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Human-readable alert rule name"},
                "target": {"type": "string", "default": "*", "description": "Target hostname/IP or '*' for all"},
                "hop": {"type": ["integer", "null"], "default": None, "description": "Null=final hop, 0=any hop, N=specific hop"},
                "metric": {"type": "string", "enum": ["latency_ms", "packet_loss_pct", "jitter_ms"], "default": "latency_ms"},
                "threshold": {"type": "number", "description": "Threshold value (ms or %)"},
                "window_samples": {"type": "integer", "default": 10},
                "cooldown_sec": {"type": "number", "default": 30.0},
                "log_file": {"type": "string", "default": ""},
                "webhook_url": {"type": "string", "default": ""},
                "sound": {"type": "boolean", "default": False},
            },
            "required": ["name", "threshold"],
        },
    },
    {
        "name": "export_csv",
        "description": "Export all real probe samples of a trace session to a CSV file.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "session_id": {"type": "string", "description": "Trace session ID"},
                "filepath": {"type": "string", "description": "Destination CSV file path"},
                "focus": {"type": "string", "default": "all"},
            },
            "required": ["session_id", "filepath"],
        },
    },
]


class McpStdioServer:
    """JSON-RPC 2.0 stdio MCP server supporting both Content-Length and NDJSON framing."""

    def __init__(self, mgr: RoutePulseManager):
        self.mgr = mgr
        self._use_content_length = False

    def handle_request(self, req: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        method = req.get("method", "")
        req_id = req.get("id")
        params = req.get("params") or {}

        # Notifications have no id and require no response
        if req_id is None and method.startswith("notifications/"):
            return None

        try:
            if method == "initialize":
                result = {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {"tools": {}},
                    "serverInfo": {
                        "name": "curocx-routepulse",
                        "version": "1.0.0",
                    },
                }
            elif method == "ping":
                result = {}
            elif method == "tools/list":
                result = {"tools": MCP_TOOLS}
            elif method == "tools/call":
                name = str(params.get("name", ""))
                arguments = params.get("arguments") or {}
                tool_data = self._dispatch_tool(name, arguments)
                result = {
                    "content": [
                        {
                            "type": "text",
                            "text": json.dumps(tool_data, indent=2),
                        }
                    ],
                    "isError": False,
                }
            else:
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32601, "message": f"Method not found: {method}"},
                }

            return {"jsonrpc": "2.0", "id": req_id, "result": result}

        except Exception as exc:
            if method == "tools/call":
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "content": [{"type": "text", "text": f"Error: {exc}"}],
                        "isError": True,
                    },
                }
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32000, "message": str(exc)},
            }

    def _dispatch_tool(self, name: str, args: Dict[str, Any]) -> Dict[str, Any]:
        if name == "start_trace":
            target = str(args["target"])
            interval = float(args.get("interval_sec", self.mgr.config.default_interval))
            sess = self.mgr.create_session(target=target, interval_sec=interval, auto_start=False)
            sess.resolve()
            sess.run_single_round()
            sess.start()
            return {
                "status": "started",
                "session_id": sess.session_id,
                "target": sess.target,
                "dest_ip": sess.dest_ip,
                "interval_sec": sess.interval_sec,
                "hops": [h.to_dict() for h in sess.get_all_hop_stats("all")],
            }

        if name == "single_traceroute":
            return self.mgr.single_traceroute(
                target=str(args["target"]),
                rounds=int(args.get("rounds", 1)),
                interval_sec=float(args.get("interval_sec", 0.5)),
                max_hops=int(args["max_hops"]) if "max_hops" in args else None,
                timeout_ms=int(args["timeout_ms"]) if "timeout_ms" in args else None,
            )

        if name == "get_stats":
            session_id = args.get("session_id")
            target = args.get("target")
            focus = str(args.get("focus", "all"))
            sess = self.mgr.get_session(session_id) if session_id else None
            if sess is None and target:
                sess = self.mgr.find_session_by_target(str(target))
            if sess is not None:
                return {
                    "session_id": sess.session_id,
                    "target": sess.target,
                    "dest_ip": sess.dest_ip,
                    "running": sess.is_running,
                    "rounds": sess.total_rounds,
                    "focus": focus,
                    "hops": [h.to_dict() for h in sess.get_all_hop_stats(focus)],
                }
            if session_id:
                meta, samples = self.mgr.storage.load_session_samples(str(session_id))
                if meta is not None:
                    by_hop: Dict[int, list] = {}
                    for s in samples:
                        by_hop.setdefault(s.ttl, []).append(s)
                    hops = [
                        compute_hop_statistics(h, by_hop[h]).to_dict()
                        for h in sorted(by_hop.keys())
                    ]
                    return {
                        "session_id": session_id,
                        "target": meta["target"],
                        "dest_ip": meta["dest_ip"],
                        "running": False,
                        "rounds": meta["total_rounds"],
                        "focus": focus,
                        "hops": hops,
                    }
            raise KeyError("Matching trace session not found")

        if name == "list_alerts":
            limit = int(args.get("events_limit", 50))
            return {
                "rules": [r.to_dict() for r in self.mgr.alerts.list_rules()],
                "events": [e.to_dict() for e in self.mgr.alerts.list_events(limit=limit)],
            }

        if name == "add_alert":
            rule = AlertRule(
                name=str(args["name"]),
                target=str(args.get("target", "*")),
                hop=int(args["hop"]) if args.get("hop") is not None else None,
                metric=str(args.get("metric", "latency_ms")),
                threshold=float(args["threshold"]),
                window_samples=int(args.get("window_samples", 10)),
                cooldown_sec=float(args.get("cooldown_sec", 30.0)),
                enabled=True,
                actions={
                    "ui_banner": True,
                    "sound": bool(args.get("sound", False)),
                    "log_file": str(args.get("log_file", "")),
                    "webhook_url": str(args.get("webhook_url", "")),
                    "webhook_method": "POST",
                    "run_command_opt_in": False,
                    "run_command": "",
                },
            )
            self.mgr.alerts.add_or_update_rule(rule)
            return {"status": "created", "rule": rule.to_dict()}

        if name == "export_csv":
            out = self.mgr.export_session_csv(
                session_id=str(args["session_id"]),
                filepath=str(args["filepath"]),
                focus=str(args.get("focus", "all")),
            )
            return {"status": "exported", "filepath": out}

        raise ValueError(f"Unknown MCP tool: {name}")

    def _read_message(self) -> Optional[Dict[str, Any]]:
        stdin = sys.stdin.buffer
        while True:
            line = stdin.readline()
            if not line:
                return None
            stripped = line.strip()
            if not stripped:
                continue
            # Content-Length header framing
            if stripped.lower().startswith(b"content-length:"):
                self._use_content_length = True
                length = int(stripped.split(b":", 1)[1].strip())
                # Consume remaining headers until blank line
                while True:
                    hdr = stdin.readline()
                    if not hdr or hdr in (b"\r\n", b"\n"):
                        break
                body = stdin.read(length)
                if not body:
                    return None
                return json.loads(body.decode("utf-8"))
            # Newline-delimited JSON framing
            return json.loads(stripped.decode("utf-8"))

    def _write_message(self, payload: Dict[str, Any]) -> None:
        raw = json.dumps(payload).encode("utf-8")
        out = sys.stdout.buffer
        if self._use_content_length:
            header = f"Content-Length: {len(raw)}\r\n\r\n".encode("ascii")
            out.write(header + raw)
        else:
            out.write(raw + b"\n")
        out.flush()

    def serve_forever(self) -> int:
        while True:
            try:
                msg = self._read_message()
            except Exception as exc:
                self._write_message(
                    {
                        "jsonrpc": "2.0",
                        "id": None,
                        "error": {"code": -32700, "message": f"Parse error: {exc}"},
                    }
                )
                continue
            if msg is None:
                break
            resp = self.handle_request(msg)
            if resp is not None:
                self._write_message(resp)
        return 0


# ---------------------------------------------------------------------------
# CLI Argument Parser & Entrypoint
# ---------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="curocx-routepulse",
        description="CurocX RoutePulse (PingPlotter) CLI & MCP Server",
    )
    parser.add_argument("--db", default=None, help="Custom SQLite database path")
    parser.add_argument(
        "--mcp",
        action="store_true",
        help="Run as a JSON-RPC 2.0 stdio MCP Server",
    )
    sub = parser.add_subparsers(dest="command")

    p_trace = sub.add_parser("trace", help="Run real multi-hop ICMP traceroute")
    p_trace.add_argument("target", help="Target hostname or IPv4 address")
    p_trace.add_argument("--count", type=int, default=3, help="Number of rounds (default: 3)")
    p_trace.add_argument("--interval", type=float, default=1.0, help="Interval in seconds")
    p_trace.add_argument("--max-hops", type=int, default=30, help="Max hops (TTL limit)")
    p_trace.add_argument("--timeout", type=int, default=2000, help="Per-probe timeout (ms)")
    p_trace.add_argument("--no-save", action="store_true", help="Do not persist to SQLite")
    p_trace.add_argument("--json", action="store_true", help="Output JSON")

    p_ping = sub.add_parser("ping", help="Run real ICMP echo ping")
    p_ping.add_argument("target", help="Target hostname or IPv4 address")
    p_ping.add_argument("--count", type=int, default=4, help="Packet count (default: 4)")
    p_ping.add_argument("--interval", type=float, default=1.0, help="Interval in seconds")
    p_ping.add_argument("--timeout", type=int, default=2000, help="Timeout (ms)")
    p_ping.add_argument("--size", type=int, default=56, help="Payload bytes")
    p_ping.add_argument("--ttl", type=int, default=64, help="IP TTL")
    p_ping.add_argument("--json", action="store_true", help="Output JSON")

    p_sess = sub.add_parser("sessions", help="List saved SQLite trace sessions")
    p_sess.add_argument("--limit", type=int, default=50)
    p_sess.add_argument("--json", action="store_true", help="Output JSON")

    p_exp = sub.add_parser("export-csv", help="Export a trace session to CSV")
    p_exp.add_argument("session_id", help="Session ID to export")
    p_exp.add_argument("--output", "-o", required=True, help="Output CSV path")
    p_exp.add_argument("--focus", default="all", help="Focus window filter")
    p_exp.add_argument("--json", action="store_true", help="Output JSON")

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    mgr = RoutePulseManager(db_path=args.db)
    try:
        if args.mcp:
            server = McpStdioServer(mgr)
            return server.serve_forever()
        if args.command == "trace":
            return cmd_trace(args, mgr)
        if args.command == "ping":
            return cmd_ping(args, mgr)
        if args.command == "sessions":
            return cmd_sessions(args, mgr)
        if args.command == "export-csv":
            return cmd_export_csv(args, mgr)
        parser.print_help()
        return 0
    finally:
        mgr.shutdown()


if __name__ == "__main__":
    raise SystemExit(main())
