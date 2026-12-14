"""CurocX AirSight — CLI & JSON-RPC 2.0 stdio MCP Server.

Commands:
    python cli.py scan [--band 2.4|5|6] [--json] [--no-trigger] [--backend auto|wlanapi|netsh]
    python cli.py interfaces [--json]
    python cli.py channels [--band 2.4|5|6] [--json]
    python cli.py export-csv <path> [--band 2.4|5|6]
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
    AccessPoint,
    PlanningEngine,
    PlanningFloor,
    VirtualAP,
    WallObstacle,
    WindowsWifiScanner,
    compute_channel_recommendations,
    export_inspector_csv,
)
else:
    from core import (
    APP_NAME,
    APP_VERSION,
    AccessPoint,
    PlanningEngine,
    PlanningFloor,
    VirtualAP,
    WallObstacle,
    WindowsWifiScanner,
    compute_channel_recommendations,
    export_inspector_csv,
)


def _normalize_band_filter(band: Optional[str]) -> Optional[str]:
    if not band:
        return None
    b = band.strip().lower()
    if b in ("all", "*"):
        return None
    if "2.4" in b or b == "24":
        return "2.4 GHz"
    if "6" in b:
        return "6 GHz"
    if "5" in b:
        return "5 GHz"
    return band


def _filter_aps(aps: List[AccessPoint], band: Optional[str]) -> List[AccessPoint]:
    bf = _normalize_band_filter(band)
    if not bf:
        return aps
    return [a for a in aps if a.band == bf]


def _print_table(headers: List[str], rows: List[List[str]]) -> None:
    if not rows:
        return
    widths = [len(h) for h in headers]
    for r in rows:
        for i, cell in enumerate(r):
            widths[i] = max(widths[i], len(cell))
    fmt = "  ".join(f"{{:<{w}}}" for w in widths)
    print(fmt.format(*headers))
    print("  ".join("-" * w for w in widths))
    for r in rows:
        print(fmt.format(*r))


def cmd_interfaces(args: argparse.Namespace) -> int:
    scanner = WindowsWifiScanner(preferred_backend=args.backend)
    ifaces, backend, err = scanner.list_interfaces()
    if args.json:
        print(
            json.dumps(
                {
                    "backend": backend,
                    "count": len(ifaces),
                    "interfaces": [i.to_dict() for i in ifaces],
                    "error": err,
                },
                indent=2,
            )
        )
        return 0 if not err else 1

    print(f"{APP_NAME} — Wi-Fi Interfaces (backend: {backend})")
    if err:
        print(f"Notice: {err}")
    if not ifaces:
        print("No Wi-Fi interfaces found.")
        return 0
    rows = [
        [
            i.name,
            i.description,
            i.state,
            i.mac_address or "-",
            i.connected_ssid or "-",
            f"{i.signal_quality}%" if i.signal_quality else "-",
        ]
        for i in ifaces
    ]
    _print_table(["Name", "Description", "State", "MAC", "Connected SSID", "Signal"], rows)
    return 0


def cmd_scan(args: argparse.Namespace) -> int:
    scanner = WindowsWifiScanner(preferred_backend=args.backend)
    snap = scanner.scan(trigger_scan=not args.no_trigger, wait_after_trigger_s=0.3)
    aps = _filter_aps(snap.aps, args.band)
    if args.json:
        payload = snap.to_dict()
        payload["aps"] = [a.to_dict() for a in aps]
        payload["ap_count"] = len(aps)
        print(json.dumps(payload, indent=2))
        return 0

    iface_label = snap.active_interface.description if snap.active_interface else "No adapter"
    print(f"{APP_NAME} — Live Wi-Fi Scan ({snap.scanner_backend} | {iface_label})")
    if snap.error:
        print(f"Status: {snap.error}")
    if not aps:
        print("No Wi-Fi access points detected.")
        return 0

    rows = [
        [
            a.display_ssid[:28],
            a.bssid,
            f"{a.rssi_dbm} dBm",
            f"{a.link_quality}%",
            a.channel_display,
            f"{a.channel_width_mhz}MHz",
            a.band,
            a.phy_type,
            a.security[:18],
            a.vendor[:22],
        ]
        for a in aps
    ]
    _print_table(
        ["SSID", "BSSID", "RSSI", "Qual", "Ch", "Width", "Band", "PHY", "Security", "Vendor"],
        rows,
    )
    return 0


def cmd_channels(args: argparse.Namespace) -> int:
    scanner = WindowsWifiScanner(preferred_backend=args.backend)
    snap = scanner.scan(trigger_scan=not args.no_trigger, wait_after_trigger_s=0.25)
    recs = compute_channel_recommendations(snap.aps)
    bf = _normalize_band_filter(args.band)
    if bf and bf in recs:
        recs_out: Dict[str, Any] = {bf: recs[bf]}
    else:
        recs_out = recs

    if args.json:
        print(
            json.dumps(
                {
                    "backend": snap.scanner_backend,
                    "ap_count": len(snap.aps),
                    "error": snap.error,
                    "recommendations": recs_out,
                },
                indent=2,
            )
        )
        return 0

    print(f"{APP_NAME} — Channel Recommendations ({len(snap.aps)} APs scanned)")
    if snap.error:
        print(f"Status: {snap.error}")
    for band, info in recs_out.items():
        print(f"\n[{band}] — {info['ap_count']} active APs")
        top = info.get("recommended", [])
        if not top:
            print("  No channel recommendations available.")
            continue
        rows = [
            [
                str(c["channel"]),
                f"{c['frequency_mhz']} MHz",
                f"{c['rating']}/100",
                f"{c['congestion_score']}",
                str(c.get("co_channel_aps", 0)),
                str(c.get("overlapping_aps", 0)),
                "DFS" if c.get("dfs") else ("Primary" if c.get("non_overlapping") else "-"),
            ]
            for c in top
        ]
        _print_table(["Ch", "Freq", "Rating", "Congestion", "Co-Ch", "Overlap", "Notes"], rows)
    return 0


def cmd_export_csv(args: argparse.Namespace) -> int:
    scanner = WindowsWifiScanner(preferred_backend=args.backend)
    snap = scanner.scan(trigger_scan=not args.no_trigger, wait_after_trigger_s=0.25)
    aps = _filter_aps(snap.aps, args.band)
    out_path = export_inspector_csv(aps, args.output)
    print(f"Exported {len(aps)} real APs to {out_path}")
    return 0


# =============================================================================
# JSON-RPC 2.0 MCP Server (stdio)
# =============================================================================

MCP_TOOLS: List[Dict[str, Any]] = [
    {
        "name": "wifi_scan",
        "description": "Scan real surrounding Wi-Fi access points on Windows (wlanapi.dll with netsh fallback). Returns exact SSID, BSSID, RSSI dBm, quality %, channel, width, band, PHY, security, vendor, and adapter status. Never generates fake data.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "band": {
                    "type": "string",
                    "description": "Optional band filter: '2.4 GHz', '5 GHz', '6 GHz', or 'All'.",
                },
                "trigger_scan": {
                    "type": "boolean",
                    "description": "Whether to trigger a fresh active Wi-Fi scan (default true).",
                    "default": True,
                },
            },
        },
    },
    {
        "name": "wifi_interfaces",
        "description": "List real Windows Wi-Fi network adapters, GUIDs, MAC addresses, radio states, and current SSID/BSSID connection status.",
        "inputSchema": {
            "type": "object",
            "properties": {},
        },
    },
    {
        "name": "channel_recommendations",
        "description": "Analyze real Wi-Fi spectrum congestion across 2.4 GHz, 5 GHz, and 6 GHz and rank the cleanest channels with co-channel & adjacent-channel interference scores.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "band": {
                    "type": "string",
                    "description": "Optional band filter ('2.4 GHz', '5 GHz', '6 GHz', or 'All').",
                },
            },
        },
    },
    {
        "name": "export_scan_csv",
        "description": "Run a real Wi-Fi scan and export the discovered AP table to a CSV file.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "output_path": {
                    "type": "string",
                    "description": "Destination file path for the exported CSV.",
                },
                "band": {
                    "type": "string",
                    "description": "Optional band filter ('2.4 GHz', '5 GHz', '6 GHz', or 'All').",
                },
            },
            "required": ["output_path"],
        },
    },
    {
        "name": "planning_predict",
        "description": "Predict real RF signal strength (dBm) at a target (x_m, y_m) coordinate using Free-Space Path Loss (FSPL) + multi-wall ray-intersection attenuation.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "x_m": {"type": "number", "description": "Target X coordinate in meters."},
                "y_m": {"type": "number", "description": "Target Y coordinate in meters."},
                "virtual_aps": {
                    "type": "array",
                    "description": "List of virtual AP objects {name, x_m, y_m, tx_power_dbm, band, channel}.",
                    "items": {"type": "object"},
                },
                "walls": {
                    "type": "array",
                    "description": "List of wall segments {x1_m, y1_m, x2_m, y2_m, material}.",
                    "items": {"type": "object"},
                },
            },
            "required": ["x_m", "y_m", "virtual_aps"],
        },
    },
]


def handle_mcp_tool_call(name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
    """Execute an MCP tool call and return MCP content payload."""
    scanner = WindowsWifiScanner(preferred_backend="auto")

    if name == "wifi_interfaces":
        ifaces, backend, err = scanner.list_interfaces()
        result = {
            "backend": backend,
            "count": len(ifaces),
            "interfaces": [i.to_dict() for i in ifaces],
            "error": err,
        }
        return {"content": [{"type": "text", "text": json.dumps(result, indent=2)}]}

    if name == "wifi_scan":
        band = arguments.get("band")
        trigger = bool(arguments.get("trigger_scan", True))
        snap = scanner.scan(trigger_scan=trigger, wait_after_trigger_s=0.25)
        aps = _filter_aps(snap.aps, band)
        result = snap.to_dict()
        result["aps"] = [a.to_dict() for a in aps]
        result["ap_count"] = len(aps)
        return {"content": [{"type": "text", "text": json.dumps(result, indent=2)}]}

    if name == "channel_recommendations":
        band = arguments.get("band")
        snap = scanner.scan(trigger_scan=True, wait_after_trigger_s=0.2)
        recs = compute_channel_recommendations(snap.aps)
        bf = _normalize_band_filter(band)
        if bf and bf in recs:
            recs = {bf: recs[bf]}
        result = {
            "backend": snap.scanner_backend,
            "ap_count": len(snap.aps),
            "error": snap.error,
            "recommendations": recs,
        }
        return {"content": [{"type": "text", "text": json.dumps(result, indent=2)}]}

    if name == "export_scan_csv":
        out_path = arguments.get("output_path")
        if not out_path:
            return {
                "isError": True,
                "content": [{"type": "text", "text": "Missing required argument: output_path"}],
            }
        band = arguments.get("band")
        snap = scanner.scan(trigger_scan=True, wait_after_trigger_s=0.2)
        aps = _filter_aps(snap.aps, band)
        saved = export_inspector_csv(aps, out_path)
        result = {"exported_count": len(aps), "output_path": str(saved.resolve()), "error": snap.error}
        return {"content": [{"type": "text", "text": json.dumps(result, indent=2)}]}

    if name == "planning_predict":
        engine = PlanningEngine()
        floor = PlanningFloor(
            id="mcp_eval",
            name="MCP Eval",
            walls=[WallObstacle.from_dict(w) for w in arguments.get("walls", [])],
            virtual_aps=[VirtualAP.from_dict(a) for a in arguments.get("virtual_aps", [])],
        )
        rssi, best_ap, walls_crossed = engine.predict_point(
            floor, float(arguments["x_m"]), float(arguments["y_m"])
        )
        result = {
            "x_m": float(arguments["x_m"]),
            "y_m": float(arguments["y_m"]),
            "predicted_rssi_dbm": round(rssi, 2) if rssi is not None else None,
            "strongest_ap": best_ap.name if best_ap else None,
            "walls_crossed": walls_crossed,
        }
        return {"content": [{"type": "text", "text": json.dumps(result, indent=2)}]}

    return {
        "isError": True,
        "content": [{"type": "text", "text": f"Unknown tool: {name}"}],
    }


def process_mcp_request(req: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Process a single JSON-RPC 2.0 MCP message and return response dict (or None for notifications)."""
    req_id = req.get("id")
    method = req.get("method", "")
    params = req.get("params") or {}

    if method == "notifications/initialized":
        return None

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {
                    "name": "curocx-airsight",
                    "version": APP_VERSION,
                },
            },
        }

    if method == "ping":
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}

    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": MCP_TOOLS}}

    if method == "tools/call":
        tool_name = params.get("name", "")
        arguments = params.get("arguments") or {}
        try:
            res = handle_mcp_tool_call(tool_name, arguments)
            return {"jsonrpc": "2.0", "id": req_id, "result": res}
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "isError": True,
                    "content": [{"type": "text", "text": f"Tool execution error: {exc}"}],
                },
            }

    if req_id is None:
        return None
    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


def run_mcp_stdio() -> int:
    """Run JSON-RPC 2.0 MCP server over stdin/stdout (newline-delimited JSON)."""
    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except json.JSONDecodeError as exc:
            err_resp = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": f"Parse error: {exc}"},
            }
            sys.stdout.write(json.dumps(err_resp) + "\n")
            sys.stdout.flush()
            continue

        resp = process_mcp_request(req)
        if resp is not None:
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="curocx-airsight",
        description=f"{APP_NAME} — Real Windows Wi-Fi Inspector, Survey & RF Planning CLI + MCP Server",
    )
    parser.add_argument("--mcp", action="store_true", help="Start JSON-RPC 2.0 stdio MCP server.")
    parser.add_argument(
        "--backend",
        choices=["auto", "wlanapi", "netsh"],
        default="auto",
        help="Preferred Windows Wi-Fi scanner backend (default: auto).",
    )

    sub = parser.add_subparsers(dest="command")

    p_scan = sub.add_parser("scan", help="Run a real Wi-Fi scan and print discovered APs.")
    p_scan.add_argument("--band", help="Filter by band: 2.4, 5, or 6.")
    p_scan.add_argument("--json", action="store_true", help="Output JSON.")
    p_scan.add_argument("--no-trigger", action="store_true", help="Read OS scan cache without triggering active scan.")
    p_scan.set_defaults(func=cmd_scan)

    p_if = sub.add_parser("interfaces", help="List Windows Wi-Fi interfaces and connection state.")
    p_if.add_argument("--json", action="store_true", help="Output JSON.")
    p_if.set_defaults(func=cmd_interfaces)

    p_ch = sub.add_parser("channels", help="Analyze spectrum congestion and recommend cleanest channels.")
    p_ch.add_argument("--band", help="Filter by band: 2.4, 5, or 6.")
    p_ch.add_argument("--json", action="store_true", help="Output JSON.")
    p_ch.add_argument("--no-trigger", action="store_true", help="Read OS scan cache without triggering active scan.")
    p_ch.set_defaults(func=cmd_channels)

    p_csv = sub.add_parser("export-csv", help="Run a real Wi-Fi scan and export AP table to CSV.")
    p_csv.add_argument("output", help="Destination CSV path.")
    p_csv.add_argument("--band", help="Filter by band: 2.4, 5, or 6.")
    p_csv.add_argument("--no-trigger", action="store_true", help="Read OS scan cache without triggering active scan.")
    p_csv.set_defaults(func=cmd_export_csv)

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.mcp:
        return run_mcp_stdio()
    if hasattr(args, "func"):
        return int(args.func(args))
    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
