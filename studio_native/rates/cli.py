"""CurocX NetLimiter (RateShield) - CLI & JSON-RPC 2.0 Stdio MCP Server.

CLI Commands:
  python cli.py apps [--json] [--active]
  python cli.py connections [--json] [--app <name>]
  python cli.py interfaces [--json]
  python cli.py rules [--json]
  python cli.py limit set <exe> [--in <kb>] [--out <kb>] [--disable]
  python cli.py block <exe> [--dir in|out|both] [--action block|allow]
  python cli.py clear-rules [--target <exe>]
  python cli.py status [--json]
  python cli.py --mcp
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

if __package__:
    from .core import NetLimiterCore, format_bytes, format_rate
else:
    from core import NetLimiterCore, format_bytes, format_rate


# ---------------------------------------------------------------------------
# MCP Tool Definitions (JSON-RPC 2.0 Stdio Server)
# ---------------------------------------------------------------------------

MCP_PROTOCOL_VERSION = "2024-11-05"

MCP_TOOLS: List[Dict[str, Any]] = [
    {
        "name": "list_apps",
        "description": "List real discovered applications with live socket counts, active rules, and WinDivert rates (when elevated).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "active_only": {
                    "type": "boolean",
                    "description": "Only return apps with active connections or traffic.",
                    "default": False,
                },
            },
        },
        "annotations": {
            "readOnlyHint": True,
            "requires_approval": False,
        },
    },
    {
        "name": "list_connections",
        "description": "List real active IPv4/IPv6 TCP and UDP connections from Windows iphlpapi.dll.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "app": {
                    "type": "string",
                    "description": "Optional executable name filter.",
                },
                "limit": {
                    "type": "integer",
                    "description": "Maximum number of connections to return.",
                    "default": 200,
                },
            },
        },
        "annotations": {
            "readOnlyHint": True,
            "requires_approval": False,
        },
    },
    {
        "name": "list_rules",
        "description": "List configured NetLimiter rules (limit, block, priority, quota) for the active or all profiles.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "all_profiles": {
                    "type": "boolean",
                    "default": False,
                },
            },
        },
        "annotations": {
            "readOnlyHint": True,
            "requires_approval": False,
        },
    },
    {
        "name": "set_speed_limit",
        "description": "Create or update a real bidirectional speed limit rule (KB/s) for an application or 'Any'.",
        "requires_approval": True,
        "inputSchema": {
            "type": "object",
            "properties": {
                "target": {
                    "type": "string",
                    "description": "Target executable name (e.g. 'chrome.exe') or 'Any'.",
                },
                "in_kbps": {
                    "type": "number",
                    "description": "Download limit in KB/s (optional).",
                },
                "out_kbps": {
                    "type": "number",
                    "description": "Upload limit in KB/s (optional).",
                },
                "enabled": {
                    "type": "boolean",
                    "default": True,
                },
            },
            "required": ["target"],
        },
        "annotations": {
            "destructiveHint": True,
            "requires_approval": True,
        },
    },
    {
        "name": "set_blocker_rule",
        "description": "Create or update a Blocker rule (block or allow) for an application or zone ('Any', 'Internet', 'LocalNetwork').",
        "requires_approval": True,
        "inputSchema": {
            "type": "object",
            "properties": {
                "target": {
                    "type": "string",
                    "description": "Target executable name or zone ('Any', 'Internet', 'LocalNetwork').",
                },
                "direction": {
                    "type": "string",
                    "enum": ["in", "out", "both"],
                    "default": "both",
                },
                "action": {
                    "type": "string",
                    "enum": ["block", "allow"],
                    "default": "block",
                },
                "enabled": {
                    "type": "boolean",
                    "default": True,
                },
            },
            "required": ["target"],
        },
        "annotations": {
            "destructiveHint": True,
            "requires_approval": True,
        },
    },
    {
        "name": "remove_rule",
        "description": "Remove an existing NetLimiter rule by its rule ID.",
        "requires_approval": True,
        "inputSchema": {
            "type": "object",
            "properties": {
                "rule_id": {
                    "type": "string",
                    "description": "Rule ID returned by list_rules.",
                },
            },
            "required": ["rule_id"],
        },
        "annotations": {
            "destructiveHint": True,
            "requires_approval": True,
        },
    },
    {
        "name": "engine_status",
        "description": "Return real-time engine diagnostics, WinDivert elevation status, active profile, and real interface rates.",
        "inputSchema": {
            "type": "object",
            "properties": {},
        },
        "annotations": {
            "readOnlyHint": True,
            "requires_approval": False,
        },
    },
]


class NetLimiterMCPServer:
    """JSON-RPC 2.0 stdio MCP server exposing CurocX RateShield tools."""

    def __init__(self, core: NetLimiterCore) -> None:
        self.core = core

    def handle_request(self, req: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        req_id = req.get("id")
        method = req.get("method", "")
        params = req.get("params") or {}

        # Notifications have no id -> no response required
        if method == "notifications/initialized":
            return None

        try:
            if method == "initialize":
                result = {
                    "protocolVersion": MCP_PROTOCOL_VERSION,
                    "capabilities": {"tools": {}},
                    "serverInfo": {
                        "name": "curocx-netlimiter",
                        "version": "1.0.0",
                    },
                }
            elif method == "ping":
                result = {}
            elif method == "tools/list":
                result = {"tools": MCP_TOOLS}
            elif method == "tools/call":
                tool_name = params.get("name", "")
                arguments = params.get("arguments") or {}
                payload = self._call_tool(tool_name, arguments)
                result = {
                    "content": [
                        {
                            "type": "text",
                            "text": json.dumps(payload, ensure_ascii=False, indent=2),
                        }
                    ],
                    "isError": False,
                }
            else:
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {
                        "code": -32601,
                        "message": f"Method not found: {method}",
                    },
                }
            if req_id is None:
                return None
            return {"jsonrpc": "2.0", "id": req_id, "result": result}
        except Exception as exc:
            if req_id is None:
                return None
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {
                    "code": -32000,
                    "message": str(exc),
                },
            }

    def _call_tool(self, name: str, args: Dict[str, Any]) -> Any:
        if name == "list_apps":
            self.core.sample_once(record_history=False)
            active_only = bool(args.get("active_only", False))
            return [a.to_dict() for a in self.core.list_apps(active_only=active_only)]

        if name == "list_connections":
            self.core.sample_once(record_history=False)
            app_f = str(args.get("app", ""))
            limit = int(args.get("limit", 200))
            conns = self.core.list_connections(app_filter=app_f)[:limit]
            return [
                {
                    "protocol": c.protocol,
                    "family": c.family,
                    "local": f"{c.local_ip}:{c.local_port}",
                    "remote": f"{c.remote_ip}:{c.remote_port}",
                    "state": c.state,
                    "pid": c.pid,
                    "exe_name": c.exe_name,
                    "exe_path": c.exe_path,
                    "zone": c.zone,
                }
                for c in conns
            ]

        if name == "list_rules":
            all_p = bool(args.get("all_profiles", False))
            return [r.to_dict() for r in self.core.list_rules(all_profiles=all_p)]

        if name == "set_speed_limit":
            target = str(args.get("target", "")).strip()
            if not target:
                raise ValueError("target is required")
            in_kbps = args.get("in_kbps")
            out_kbps = args.get("out_kbps")
            if in_kbps is None and out_kbps is None:
                raise ValueError("At least one of in_kbps or out_kbps must be provided")
            enabled = bool(args.get("enabled", True))
            rules = self.core.set_speed_limit(
                target=target,
                in_kbps=float(in_kbps) if in_kbps is not None else None,
                out_kbps=float(out_kbps) if out_kbps is not None else None,
                enabled=enabled,
            )
            return {"ok": True, "rules": [r.to_dict() for r in rules]}

        if name == "set_blocker_rule":
            target = str(args.get("target", "")).strip()
            if not target:
                raise ValueError("target is required")
            direction = str(args.get("direction", "both"))
            action = str(args.get("action", "block"))
            enabled = bool(args.get("enabled", True))
            rules = self.core.set_blocker_rule(
                target=target, direction=direction, action=action, enabled=enabled
            )
            return {"ok": True, "rules": [r.to_dict() for r in rules]}

        if name == "remove_rule":
            rule_id = str(args.get("rule_id", "")).strip()
            if not rule_id:
                raise ValueError("rule_id is required")
            removed = self.core.remove_rule(rule_id)
            return {"ok": removed, "rule_id": rule_id}

        if name == "engine_status":
            self.core.sample_once(record_history=False)
            return self.core.engine_status()

        raise ValueError(f"Unknown tool: {name}")

    def serve_stdio(self) -> int:
        for line in sys.stdin:
            raw = line.strip()
            if not raw:
                continue
            try:
                req = json.loads(raw)
            except json.JSONDecodeError as exc:
                err_resp = {
                    "jsonrpc": "2.0",
                    "id": None,
                    "error": {"code": -32700, "message": f"Parse error: {exc}"},
                }
                sys.stdout.write(json.dumps(err_resp, ensure_ascii=False) + "\n")
                sys.stdout.flush()
                continue
            resp = self.handle_request(req)
            if resp is not None:
                sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
                sys.stdout.flush()
        return 0


# ---------------------------------------------------------------------------
# CLI Runner
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="curocx-netlimiter",
        description="CurocX RateShield (NetLimiter) CLI & MCP Server",
    )
    parser.add_argument("--db", type=str, default=None, help="Optional SQLite DB path")
    parser.add_argument("--mcp", action="store_true", help="Run JSON-RPC 2.0 stdio MCP server")

    sub = parser.add_subparsers(dest="cmd")

    p_apps = sub.add_parser("apps", help="List discovered applications")
    p_apps.add_argument("--json", action="store_true", dest="as_json")
    p_apps.add_argument("--active", action="store_true")

    p_conns = sub.add_parser("connections", help="List active TCP/UDP connections")
    p_conns.add_argument("--json", action="store_true", dest="as_json")
    p_conns.add_argument("--app", type=str, default="")

    p_if = sub.add_parser("interfaces", help="List network interfaces")
    p_if.add_argument("--json", action="store_true", dest="as_json")

    p_rules = sub.add_parser("rules", help="List configured rules")
    p_rules.add_argument("--json", action="store_true", dest="as_json")
    p_rules.add_argument("--all-profiles", action="store_true")

    p_lim = sub.add_parser("limit", help="Manage speed limits")
    lim_sub = p_lim.add_subparsers(dest="limit_cmd")
    p_lim_set = lim_sub.add_parser("set", help="Set speed limit in KB/s")
    p_lim_set.add_argument("exe", type=str, help="Target exe name or 'Any'")
    p_lim_set.add_argument("--in", dest="in_kb", type=float, default=None, help="Download limit (KB/s)")
    p_lim_set.add_argument("--out", dest="out_kb", type=float, default=None, help="Upload limit (KB/s)")
    p_lim_set.add_argument("--disable", action="store_true")

    p_blk = sub.add_parser("block", help="Create or update a Blocker rule")
    p_blk.add_argument("exe", type=str, help="Target exe name or zone")
    p_blk.add_argument("--dir", dest="direction", choices=["in", "out", "both"], default="both")
    p_blk.add_argument("--action", choices=["block", "allow"], default="block")

    p_clr = sub.add_parser("clear-rules", help="Remove rules")
    p_clr.add_argument("--target", type=str, default=None)

    p_st = sub.add_parser("status", help="Show engine status")
    p_st.add_argument("--json", action="store_true", dest="as_json")

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    db_path = Path(args.db) if args.db else None
    core = NetLimiterCore(db_path=db_path, auto_start_shaper=False)
    try:
        if args.mcp:
            server = NetLimiterMCPServer(core)
            return server.serve_stdio()

        if not args.cmd:
            parser.print_help()
            return 0

        if args.cmd == "apps":
            core.sample_once(record_history=False)
            apps = core.list_apps(active_only=args.active)
            if args.as_json:
                print(json.dumps([a.to_dict() for a in apps], ensure_ascii=False, indent=2))
            else:
                print(f"{'UYGULAMA':<30} {'İND':>12} {'YÜK':>12} {'BAĞ':>6} {'İÇE SINIR':>12} {'DIŞA SINIR':>12}")
                print("-" * 88)
                for a in apps:
                    in_l = format_rate(a.in_limit_bps) if (a.in_limit_bps and a.in_limit_enabled) else "-"
                    out_l = format_rate(a.out_limit_bps) if (a.out_limit_bps and a.out_limit_enabled) else "-"
                    print(
                        f"{a.name[:29]:<30} {format_rate(a.dl_rate_bps):>12} "
                        f"{format_rate(a.ul_rate_bps):>12} {a.conn_count:>6} {in_l:>12} {out_l:>12}"
                    )
            return 0

        if args.cmd == "connections":
            core.sample_once(record_history=False)
            conns = core.list_connections(app_filter=args.app)
            if args.as_json:
                data = [
                    {
                        "protocol": c.protocol, "family": c.family,
                        "local": f"{c.local_ip}:{c.local_port}",
                        "remote": f"{c.remote_ip}:{c.remote_port}",
                        "state": c.state, "pid": c.pid, "exe": c.exe_name, "zone": c.zone,
                    }
                    for c in conns
                ]
                print(json.dumps(data, ensure_ascii=False, indent=2))
            else:
                print(f"{'PROTO':<6} {'PID':>6} {'UYGULAMA':<24} {'YEREL':<24} {'UZAK':<24} {'DURUM':<12}")
                print("-" * 100)
                for c in conns[:150]:
                    laddr = f"{c.local_ip}:{c.local_port}"
                    raddr = f"{c.remote_ip}:{c.remote_port}"
                    print(f"{c.protocol:<6} {c.pid:>6} {c.exe_name[:23]:<24} {laddr[:23]:<24} {raddr[:23]:<24} {c.state:<12}")
            return 0

        if args.cmd == "interfaces":
            core.sample_once(record_history=False)
            ifaces = core.list_interfaces()
            if args.as_json:
                print(json.dumps([i.to_dict() for i in ifaces], ensure_ascii=False, indent=2))
            else:
                print(f"{'ARAYÜZ':<26} {'DURUM':<8} {'IPv4':<16} {'ALINAN':>12} {'GÖNDERİLEN':>12}")
                print("-" * 78)
                for i in ifaces:
                    st = "Aktif" if i.is_up else "Pasif"
                    print(
                        f"{i.name[:25]:<26} {st:<8} {i.ipv4 or '-':<16} "
                        f"{format_bytes(i.bytes_recv):>12} {format_bytes(i.bytes_sent):>12}"
                    )
            return 0

        if args.cmd == "rules":
            rules = core.list_rules(all_profiles=args.all_profiles)
            if args.as_json:
                print(json.dumps([r.to_dict() for r in rules], ensure_ascii=False, indent=2))
            else:
                print(f"{'ID':<14} {'TÜR':<10} {'YÖN':<6} {'HEDEF':<24} {'DEĞER':<16} {'DURUM':<8}")
                print("-" * 82)
                for r in rules:
                    val = format_rate(float(r.value)) if r.rule_type == "limit" else r.value
                    st = "Aktif" if r.enabled else "Pasif"
                    print(f"{r.id:<14} {r.rule_type:<10} {r.direction:<6} {r.target[:23]:<24} {val:<16} {st:<8}")
            return 0

        if args.cmd == "limit":
            if args.limit_cmd != "set":
                print("Kullanım: cli.py limit set <exe> [--in <kb>] [--out <kb>]", file=sys.stderr)
                return 2
            if args.in_kb is None and args.out_kb is None:
                print("Hata: --in veya --out değerinden en az biri belirtilmelidir.", file=sys.stderr)
                return 2
            res = core.set_speed_limit(
                target=args.exe,
                in_kbps=args.in_kb,
                out_kbps=args.out_kb,
                enabled=not args.disable,
            )
            print(json.dumps([r.to_dict() for r in res], ensure_ascii=False, indent=2))
            return 0

        if args.cmd == "block":
            res = core.set_blocker_rule(
                target=args.exe,
                direction=args.direction,
                action=args.action,
                enabled=True,
            )
            print(json.dumps([r.to_dict() for r in res], ensure_ascii=False, indent=2))
            return 0

        if args.cmd == "clear-rules":
            removed = core.clear_rules(target=args.target)
            print(json.dumps({"removed": removed, "target": args.target}, ensure_ascii=False))
            return 0

        if args.cmd == "status":
            core.sample_once(record_history=False)
            st = core.engine_status()
            if args.as_json:
                print(json.dumps(st, ensure_ascii=False, indent=2))
            else:
                for k, v in st.items():
                    print(f"{k:<20}: {v}")
            return 0

        return 0
    finally:
        core.stop()


if __name__ == "__main__":
    raise SystemExit(main())
