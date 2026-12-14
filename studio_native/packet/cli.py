"""CurocX PacketScope — CLI & JSON-RPC 2.0 Stdio MCP Server.

CLI usage:
    python cli.py interfaces [--json]
    python cli.py read <file.pcap> [--filter "tcp"] [--limit 50] [--tree] [--json]
    python cli.py stats <file.pcap> [--filter "..."] [--interval 1.0] [--json]
    python cli.py follow <file.pcap> [--proto tcp|udp] [--stream 0] [--format ascii|hex|raw] [--json]
    python cli.py capture [--interface "..."] [--duration 5] [--filter "..."] [--out file.pcap] [--json]
    python cli.py --mcp
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

if __package__:
    from .core import (
    CaptureBackendError,
    CapturePermissionError,
    FilterSyntaxError,
    PacketScopeEngine,
    compile_filter,
    follow_stream,
    is_elevated,
    list_interfaces,
    read_pcap,
    validate_filter,
    windivert_available,
    write_pcap,
)
else:
    from core import (
    CaptureBackendError,
    CapturePermissionError,
    FilterSyntaxError,
    PacketScopeEngine,
    compile_filter,
    follow_stream,
    is_elevated,
    list_interfaces,
    read_pcap,
    validate_filter,
    windivert_available,
    write_pcap,
)

MCP_SERVER_NAME = "curocx-packetscope"
MCP_SERVER_VERSION = "1.0.0"
MCP_PROTOCOL_VERSION = "2024-11-05"


# ---------------------------------------------------------------------------
# CLI Command Implementations
# ---------------------------------------------------------------------------
def cmd_interfaces(args: argparse.Namespace) -> int:
    ifaces = list_interfaces()
    if args.json:
        print(
            json.dumps(
                {
                    "elevated": is_elevated(),
                    "windivert_available": windivert_available()[0],
                    "interfaces": [i.to_dict() for i in ifaces],
                },
                indent=2,
            )
        )
        return 0

    print(f"{'Interface':<32} {'State':<6} {'Speed':<10} {'IPv4':<18} {'MAC':<18} {'RX/TX Pkts'}")
    print("-" * 104)
    for it in ifaces:
        state = "UP" if it.is_up else "DOWN"
        speed = f"{it.speed_mbps} Mbps" if it.speed_mbps else "-"
        ip4 = it.ipv4[0] if it.ipv4 else "-"
        mac = it.mac or "-"
        print(
            f"{it.name[:31]:<32} {state:<6} {speed:<10} {ip4:<18} {mac:<18} "
            f"{it.packets_recv}/{it.packets_sent}"
        )
    return 0


def cmd_read(args: argparse.Namespace) -> int:
    packets = read_pcap(args.file)
    if args.filter:
        ok, msg = validate_filter(args.filter)
        if not ok:
            print(f"Invalid display filter: {msg}", file=sys.stderr)
            return 2
        packets = compile_filter(args.filter).apply(packets)

    start = max(0, int(args.offset or 0))
    sliced = packets[start : start + args.limit] if args.limit and args.limit > 0 else packets[start:]

    if args.json:
        print(
            json.dumps(
                {
                    "file": str(Path(args.file).resolve()),
                    "total_matched": len(packets),
                    "returned": len(sliced),
                    "packets": [p.to_dict(include_tree=args.tree) for p in sliced],
                },
                indent=2,
            )
        )
        return 0

    print(f"{'No.':>5} {'Time':>10} {'Source':<22} {'Destination':<22} {'Proto':<8} {'Len':>5}  Info")
    print("-" * 112)
    for p in sliced:
        print(
            f"{p.number:>5} {p.rel_time:>10.6f} {p.src[:21]:<22} {p.dst[:21]:<22} "
            f"{p.protocol:<8} {p.orig_len:>5}  {p.info}"
        )
        if args.tree:
            for layer in p.tree:
                print(f"    + {layer.display_text()} [off={layer.offset}, len={layer.length}]")
                for ch in layer.children:
                    print(f"        - {ch.display_text()} [off={ch.offset}, len={ch.length}]")
    return 0


def cmd_stats(args: argparse.Namespace) -> int:
    engine = PacketScopeEngine()
    engine.open_file(args.file)
    if args.filter:
        ok, msg = engine.set_filter(args.filter)
        if not ok:
            print(f"Invalid display filter: {msg}", file=sys.stderr)
            return 2
    stats = engine.statistics(filtered_only=bool(args.filter), io_interval=args.interval)

    if args.json:
        print(json.dumps(stats, indent=2))
        return 0

    print(f"File: {Path(args.file).resolve()}")
    print(f"Total Packets: {stats['total_packets']}   Total Bytes: {stats['total_bytes']}")
    print("\nProtocol Hierarchy:")
    print(f"  {'Protocol':<12} {'Packets':>8} {'% Pkts':>8} {'Bytes':>10} {'% Bytes':>8}")
    for row in stats["protocol_hierarchy"]:
        print(
            f"  {row['protocol']:<12} {row['packets']:>8} {row['pct_packets']:>7.2f}% "
            f"{row['bytes']:>10} {row['pct_bytes']:>7.2f}%"
        )

    print("\nTop Conversations:")
    for c in stats["conversations"][:15]:
        ep_a = f"{c['addr_a']}:{c['port_a']}" if c["port_a"] is not None else c["addr_a"]
        ep_b = f"{c['addr_b']}:{c['port_b']}" if c["port_b"] is not None else c["addr_b"]
        print(
            f"  [{c['proto']:<4}] {ep_a:<24} <-> {ep_b:<24}  "
            f"pkts={c['packets']:<6} bytes={c['bytes']:<8} dur={c['duration']:.3f}s"
        )
    return 0


def cmd_follow(args: argparse.Namespace) -> int:
    packets = read_pcap(args.file)
    res = follow_stream(packets, args.proto, args.stream)
    if args.json:
        print(json.dumps(res.to_dict(), indent=2))
        return 0

    if res.packet_count == 0:
        print(f"No packets found for {args.proto.upper()} stream {args.stream}.")
        return 1

    print(
        f"Stream {args.proto.upper()} #{res.stream_id}: {res.client} <-> {res.server} "
        f"({res.packet_count} packets, {res.total_bytes} payload bytes)"
    )
    print("-" * 80)
    if args.format == "hex":
        print(res.format_hexdump())
    elif args.format == "raw":
        print(res.format_raw_hex())
    else:
        print(res.format_ascii())
    return 0


def cmd_capture(args: argparse.Namespace) -> int:
    engine = PacketScopeEngine()
    if args.filter:
        ok, msg = engine.set_filter(args.filter)
        if not ok:
            print(f"Invalid display filter: {msg}", file=sys.stderr)
            return 2

    try:
        backend = engine.start_capture(
            interface_name=args.interface or "",
            capture_filter=args.capture_filter or "true",
        )
    except (CapturePermissionError, CaptureBackendError) as exc:
        if args.json:
            print(json.dumps({"ok": False, "error": str(exc), "elevated": is_elevated()}, indent=2))
        else:
            print(f"Capture error: {exc}", file=sys.stderr)
        return 1

    start_t = time.monotonic()
    duration = max(0.5, float(args.duration))
    max_pkts = int(args.max_packets) if args.max_packets else 0

    try:
        while time.monotonic() - start_t < duration:
            if max_pkts > 0 and len(engine.packets) >= max_pkts:
                break
            time.sleep(0.05)
    except KeyboardInterrupt:
        pass
    finally:
        engine.stop_capture()

    matched = engine.filtered_packets()
    saved_count = 0
    if args.out:
        saved_count = write_pcap(args.out, matched)

    if args.json:
        print(
            json.dumps(
                {
                    "ok": True,
                    "backend": backend,
                    "duration_sec": round(time.monotonic() - start_t, 3),
                    "captured_total": len(engine.packets),
                    "matched_total": len(matched),
                    "saved_to": str(Path(args.out).resolve()) if args.out else None,
                    "saved_packets": saved_count,
                    "packets": [p.to_dict() for p in matched[:200]],
                },
                indent=2,
            )
        )
        return 0

    print(
        f"Captured {len(engine.packets)} packets ({len(matched)} matched) via {backend} "
        f"in {time.monotonic() - start_t:.2f}s."
    )
    if args.out:
        print(f"Saved {saved_count} packets to {args.out}")
    for p in matched[:50]:
        print(f"{p.number:>5} {p.rel_time:>8.4f} {p.src:<20} -> {p.dst:<20} {p.protocol:<6} {p.orig_len:>5} {p.info}")
    return 0


# ---------------------------------------------------------------------------
# MCP JSON-RPC 2.0 Stdio Server
# ---------------------------------------------------------------------------
MCP_TOOLS: list[dict[str, Any]] = [
    {
        "name": "list_interfaces",
        "description": "List real local network interfaces, IPv4/IPv6/MAC addresses, link speeds, and live RX/TX counters via psutil (instant, never hangs).",
        "inputSchema": {
            "type": "object",
            "properties": {},
        },
    },
    {
        "name": "read_pcap",
        "description": "Read and dissect packets from a .pcap or .pcapng file using pure-Python multi-layer dissection (Ethernet, ARP, IPv4/IPv6, ICMP, TCP, UDP, DNS, HTTP, TLS SNI).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Path to .pcap or .pcapng file"},
                "filter": {"type": "string", "description": "Optional Wireshark-style display filter"},
                "limit": {"type": "integer", "description": "Maximum packets to return (default 100)", "default": 100},
                "offset": {"type": "integer", "description": "Starting packet offset (default 0)", "default": 0},
                "include_tree": {"type": "boolean", "description": "Include full protocol tree with byte offsets", "default": False},
            },
            "required": ["path"],
        },
    },
    {
        "name": "filter_packets",
        "description": "Validate and evaluate a Wireshark-style display filter against a .pcap or .pcapng file.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Path to .pcap or .pcapng file"},
                "filter": {"type": "string", "description": "Wireshark-style display filter expression"},
                "limit": {"type": "integer", "description": "Maximum matching packets to return", "default": 100},
            },
            "required": ["path", "filter"],
        },
    },
    {
        "name": "pcap_statistics",
        "description": "Compute real Protocol Hierarchy, Endpoints, Conversations, and I/O Graph statistics from a .pcap or .pcapng file.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Path to .pcap or .pcapng file"},
                "filter": {"type": "string", "description": "Optional display filter before computing statistics"},
                "io_interval": {"type": "number", "description": "I/O graph time bucket size in seconds (default 1.0)", "default": 1.0},
            },
            "required": ["path"],
        },
    },
    {
        "name": "follow_stream",
        "description": "Reassemble bidirectional TCP or UDP stream payload segments from a .pcap or .pcapng file.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Path to .pcap or .pcapng file"},
                "proto": {"type": "string", "enum": ["tcp", "udp"], "default": "tcp"},
                "stream_id": {"type": "integer", "description": "0-based stream index", "default": 0},
                "format": {"type": "string", "enum": ["ascii", "hex", "raw"], "default": "ascii"},
            },
            "required": ["path"],
        },
    },
    {
        "name": "capture_packets",
        "description": "Perform a live sniff-only packet capture via WinDivert 2.2 (requires Administrator privileges and explicit user approval).",
        "annotations": {
            "requires_approval": True,
            "readOnlyHint": True,
            "destructiveHint": False,
        },
        "requires_approval": True,
        "inputSchema": {
            "type": "object",
            "properties": {
                "approved": {
                    "type": "boolean",
                    "description": "Must be true to confirm user approval for live packet capture.",
                    "default": False,
                },
                "interface": {"type": "string", "description": "Interface name or empty for all interfaces"},
                "duration_sec": {"type": "number", "description": "Capture duration in seconds (0.5 - 30.0)", "default": 3.0},
                "display_filter": {"type": "string", "description": "Optional display filter applied to captured packets"},
                "capture_filter": {"type": "string", "description": "Optional WinDivert capture filter (default 'true')"},
                "out_pcap": {"type": "string", "description": "Optional .pcap output file path"},
                "max_packets": {"type": "integer", "description": "Maximum packets to capture (default 500)", "default": 500},
            },
        },
    },
]


def _mcp_dispatch_tool(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    if name == "list_interfaces":
        ifaces = list_interfaces()
        wd_ok, wd_path = windivert_available()
        return {
            "elevated": is_elevated(),
            "windivert_available": wd_ok,
            "windivert_path": wd_path,
            "interfaces": [i.to_dict() for i in ifaces],
        }

    if name == "read_pcap":
        path = arguments.get("path", "")
        flt = arguments.get("filter", "")
        limit = max(1, min(int(arguments.get("limit", 100)), 2000))
        offset = max(0, int(arguments.get("offset", 0)))
        include_tree = bool(arguments.get("include_tree", False))
        pkts = read_pcap(path)
        if flt:
            pkts = compile_filter(flt).apply(pkts)
        sliced = pkts[offset : offset + limit]
        return {
            "path": str(Path(path).resolve()),
            "total_matched": len(pkts),
            "offset": offset,
            "returned": len(sliced),
            "packets": [p.to_dict(include_tree=include_tree) for p in sliced],
        }

    if name == "filter_packets":
        path = arguments.get("path", "")
        flt = arguments.get("filter", "")
        limit = max(1, min(int(arguments.get("limit", 100)), 2000))
        ok, msg = validate_filter(flt)
        if not ok:
            return {"valid": False, "error": msg, "matched": 0, "packets": []}
        all_pkts = read_pcap(path)
        matched = compile_filter(flt).apply(all_pkts)
        return {
            "valid": True,
            "filter": flt,
            "total_packets": len(all_pkts),
            "matched": len(matched),
            "packets": [p.to_dict() for p in matched[:limit]],
        }

    if name == "pcap_statistics":
        path = arguments.get("path", "")
        flt = arguments.get("filter", "")
        io_interval = float(arguments.get("io_interval", 1.0))
        engine = PacketScopeEngine()
        engine.open_file(path)
        if flt:
            ok, msg = engine.set_filter(flt)
            if not ok:
                raise FilterSyntaxError(msg)
        return engine.statistics(filtered_only=bool(flt), io_interval=io_interval)

    if name == "follow_stream":
        path = arguments.get("path", "")
        proto = str(arguments.get("proto", "tcp")).lower()
        stream_id = int(arguments.get("stream_id", 0))
        fmt = str(arguments.get("format", "ascii")).lower()
        pkts = read_pcap(path)
        res = follow_stream(pkts, proto, stream_id)
        out = res.to_dict()
        if fmt == "hex":
            out["formatted"] = res.format_hexdump()
        elif fmt == "raw":
            out["formatted"] = res.format_raw_hex()
        else:
            out["formatted"] = res.format_ascii()
        return out

    if name == "capture_packets":
        if not bool(arguments.get("approved", False)):
            return {
                "ok": False,
                "requires_approval": True,
                "error": "User approval required for live packet capture. Re-call with approved=true after confirming.",
                "elevated": is_elevated(),
            }
        duration = max(0.5, min(float(arguments.get("duration_sec", 3.0)), 30.0))
        max_packets = max(1, min(int(arguments.get("max_packets", 500)), 5000))
        iface = str(arguments.get("interface", ""))
        dflt = str(arguments.get("display_filter", ""))
        cflt = str(arguments.get("capture_filter", "true"))
        out_pcap = arguments.get("out_pcap")

        engine = PacketScopeEngine()
        if dflt:
            ok, msg = engine.set_filter(dflt)
            if not ok:
                raise FilterSyntaxError(msg)

        backend = engine.start_capture(interface_name=iface, capture_filter=cflt)
        t0 = time.monotonic()
        try:
            while time.monotonic() - t0 < duration:
                if len(engine.packets) >= max_packets:
                    break
                time.sleep(0.05)
        finally:
            engine.stop_capture()

        matched = engine.filtered_packets()
        saved = write_pcap(out_pcap, matched) if out_pcap else 0
        return {
            "ok": True,
            "backend": backend,
            "duration_sec": round(time.monotonic() - t0, 3),
            "captured_total": len(engine.packets),
            "matched_total": len(matched),
            "saved_packets": saved,
            "packets": [p.to_dict() for p in matched[:200]],
        }

    raise ValueError(f"Unknown tool: {name}")


def _mcp_write(obj: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def run_mcp_stdio() -> int:
    """Run JSON-RPC 2.0 MCP server over stdin/stdout (newline-delimited JSON)."""
    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except json.JSONDecodeError as exc:
            _mcp_write(
                {
                    "jsonrpc": "2.0",
                    "id": None,
                    "error": {"code": -32700, "message": f"Parse error: {exc}"},
                }
            )
            continue

        req_id = req.get("id")
        method = req.get("method", "")
        params = req.get("params") or {}

        if method == "notifications/initialized":
            continue

        if method == "initialize":
            _mcp_write(
                {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "protocolVersion": MCP_PROTOCOL_VERSION,
                        "capabilities": {"tools": {}},
                        "serverInfo": {
                            "name": MCP_SERVER_NAME,
                            "version": MCP_SERVER_VERSION,
                        },
                    },
                }
            )
            continue

        if method == "ping":
            _mcp_write({"jsonrpc": "2.0", "id": req_id, "result": {}})
            continue

        if method == "tools/list":
            _mcp_write({"jsonrpc": "2.0", "id": req_id, "result": {"tools": MCP_TOOLS}})
            continue

        if method == "tools/call":
            tool_name = params.get("name", "")
            tool_args = params.get("arguments") or {}
            try:
                result_data = _mcp_dispatch_tool(tool_name, tool_args)
                _mcp_write(
                    {
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "result": {
                            "content": [
                                {
                                    "type": "text",
                                    "text": json.dumps(result_data, ensure_ascii=False, indent=2),
                                }
                            ],
                            "isError": False,
                        },
                    }
                )
            except Exception as exc:
                _mcp_write(
                    {
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "result": {
                            "content": [
                                {
                                    "type": "text",
                                    "text": json.dumps({"error": str(exc)}, ensure_ascii=False),
                                }
                            ],
                            "isError": True,
                        },
                    }
                )
            continue

        if req_id is not None:
            _mcp_write(
                {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32601, "message": f"Method not found: {method}"},
                }
            )
    return 0


# ---------------------------------------------------------------------------
# Argument Parser
# ---------------------------------------------------------------------------
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="curocx-packetscope",
        description="CurocX PacketScope — Live Packet & Protocol Analyzer CLI / MCP Server",
    )
    parser.add_argument("--mcp", action="store_true", help="Run as JSON-RPC 2.0 stdio MCP server")
    sub = parser.add_subparsers(dest="command")

    p_if = sub.add_parser("interfaces", help="List real network interfaces (psutil)")
    p_if.add_argument("--json", action="store_true", help="Output JSON")
    p_if.set_defaults(func=cmd_interfaces)

    p_rd = sub.add_parser("read", help="Read and dissect a .pcap or .pcapng file")
    p_rd.add_argument("file", help="Path to .pcap or .pcapng file")
    p_rd.add_argument("--filter", "-Y", default="", help="Wireshark-style display filter")
    p_rd.add_argument("--limit", "-n", type=int, default=0, help="Max packets to display")
    p_rd.add_argument("--offset", type=int, default=0, help="Start offset")
    p_rd.add_argument("--tree", action="store_true", help="Include protocol dissection tree")
    p_rd.add_argument("--json", action="store_true", help="Output JSON")
    p_rd.set_defaults(func=cmd_read)

    p_st = sub.add_parser("stats", help="Compute protocol hierarchy, endpoints, conversations & I/O graph")
    p_st.add_argument("file", help="Path to .pcap or .pcapng file")
    p_st.add_argument("--filter", "-Y", default="", help="Optional display filter")
    p_st.add_argument("--interval", type=float, default=1.0, help="I/O graph interval in seconds")
    p_st.add_argument("--json", action="store_true", help="Output JSON")
    p_st.set_defaults(func=cmd_stats)

    p_fl = sub.add_parser("follow", help="Follow TCP or UDP stream")
    p_fl.add_argument("file", help="Path to .pcap or .pcapng file")
    p_fl.add_argument("--proto", choices=["tcp", "udp"], default="tcp", help="Transport protocol")
    p_fl.add_argument("--stream", type=int, default=0, help="0-based stream ID")
    p_fl.add_argument("--format", choices=["ascii", "hex", "raw"], default="ascii", help="Output format")
    p_fl.add_argument("--json", action="store_true", help="Output JSON")
    p_fl.set_defaults(func=cmd_follow)

    p_cap = sub.add_parser("capture", help="Capture live packets via WinDivert (requires Admin)")
    p_cap.add_argument("--interface", "-i", default="", help="Interface name (empty = all)")
    p_cap.add_argument("--duration", "-d", type=float, default=5.0, help="Capture duration in seconds")
    p_cap.add_argument("--filter", "-Y", default="", help="Display filter applied to captured packets")
    p_cap.add_argument("--capture-filter", default="true", help="WinDivert capture filter expression")
    p_cap.add_argument("--out", "-w", default="", help="Write captured packets to .pcap file")
    p_cap.add_argument("--max-packets", type=int, default=0, help="Stop after capturing N packets")
    p_cap.add_argument("--json", action="store_true", help="Output JSON")
    p_cap.set_defaults(func=cmd_capture)

    return parser


def main(argv: list[str] | None = None) -> int:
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
