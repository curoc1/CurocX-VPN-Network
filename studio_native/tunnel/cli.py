"""CurocX TunnelGuard (CurocX-WireGuard) — CLI & JSON-RPC 2.0 Stdio MCP Server.

Usage:
    python cli.py list [--json]
    python cli.py show <name> [--include-private] [--json]
    python cli.py genkey [--psk] [--json]
    python cli.py create <name> [--address 10.66.66.10/32] [--dns 1.1.1.1] [--endpoint host:51820] [--peer-pubkey KEY] [--allowed-ips 0.0.0.0/0,::/0] [--keepalive 25] [--psk] [--overwrite] [--json]
    python cli.py import <path.conf|path.zip> [--overwrite] [--json]
    python cli.py export-zip <dest.zip> [--json]
    python cli.py validate <path.conf> [--json]
    python cli.py status [name] [--json]
    python cli.py activate <name> [--json]
    python cli.py deactivate <name> [--json]
    python cli.py --mcp
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

if __package__:
    from .core import (
    APP_ID,
    APP_NAME,
    APP_VERSION,
    WireGuardManager,
    build_client_template_config,
    format_bytes,
    format_handshake_age,
    generate_keypair,
    parse_and_validate_config,
)
else:
    from core import (
    APP_ID,
    APP_NAME,
    APP_VERSION,
    WireGuardManager,
    build_client_template_config,
    format_bytes,
    format_handshake_age,
    generate_keypair,
    parse_and_validate_config,
)

# ---------------------------------------------------------------------------
# MCP Server (JSON-RPC 2.0 over stdio)
# ---------------------------------------------------------------------------

MCP_PROTOCOL_VERSION = "2024-11-05"

MCP_TOOLS: List[Dict[str, Any]] = [
    {
        "name": "list_tunnels",
        "description": (
            "List all managed WireGuard tunnels from data/tunnels/ and all discovered "
            "Windows WireGuardTunnel$* services with real live active state, OS adapter stats, "
            "and wg.exe dump data when elevated."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "include_live": {
                    "type": "boolean",
                    "default": True,
                    "description": "Query real live Windows services, OS adapter stats, and wg.exe dump (default true).",
                },
            },
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False},
    },
    {
        "name": "get_tunnel_config",
        "description": (
            "Return parsed WireGuard [Interface] and [Peer] configuration and validation status "
            "for a specific tunnel by name. Private keys are omitted by default unless include_private=true."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Tunnel name (without .conf extension)."},
                "include_private": {
                    "type": "boolean",
                    "default": False,
                    "description": "Include raw PrivateKey / PresharedKey values (default false).",
                },
            },
            "required": ["name"],
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False},
    },
    {
        "name": "generate_keypair",
        "description": (
            "Generate a real Curve25519 / X25519 WireGuard private+public keypair "
            "(and optional 256-bit PresharedKey) using wg.exe or cryptography.x25519."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "include_psk": {
                    "type": "boolean",
                    "default": False,
                    "description": "Also generate a WireGuard PresharedKey.",
                },
            },
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False},
    },
    {
        "name": "validate_config",
        "description": (
            "Parse and validate WireGuard .conf configuration text or file path with line-level "
            "errors, warnings, derived PublicKey, and kill-switch detection."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "config_text": {
                    "type": "string",
                    "description": "Raw WireGuard .conf text to validate.",
                },
                "path": {
                    "type": "string",
                    "description": "Optional path to a .conf file on disk (used if config_text is not supplied).",
                },
            },
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False},
    },
    {
        "name": "live_status",
        "description": (
            "Query real live WireGuard tunnel status across Windows services, OS network adapters "
            "(IPv4/IPv6, MTU, RX/TX bytes & packets), and wg.exe dump (handshakes, endpoints, peer RX/TX)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {
                    "type": "string",
                    "description": "Optional specific tunnel name to filter.",
                },
            },
        },
        "annotations": {"readOnlyHint": True, "destructiveHint": False},
    },
    {
        "name": "activate_tunnel",
        "description": (
            "Install and start a real Windows WireGuard tunnel service via wireguard.exe /installtunnelservice. "
            "Requires explicit approval (approved=true) and Administrator privileges."
        ),
        "requires_approval": True,
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Tunnel name to activate."},
                "approved": {
                    "type": "boolean",
                    "default": False,
                    "description": "Must be true after explicit user confirmation.",
                },
            },
            "required": ["name", "approved"],
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": True},
    },
    {
        "name": "deactivate_tunnel",
        "description": (
            "Stop and remove a real Windows WireGuard tunnel service via wireguard.exe /uninstalltunnelservice. "
            "Requires explicit approval (approved=true) and Administrator privileges."
        ),
        "requires_approval": True,
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Tunnel name to deactivate."},
                "approved": {
                    "type": "boolean",
                    "default": False,
                    "description": "Must be true after explicit user confirmation.",
                },
            },
            "required": ["name", "approved"],
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": True},
    },
]


class WireGuardMCPServer:
    """JSON-RPC 2.0 stdio MCP server for CurocX TunnelGuard."""

    def __init__(self, manager: WireGuardManager) -> None:
        self.manager = manager

    def handle_request(self, req: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        if not isinstance(req, dict):
            return self._error(None, -32600, "Invalid JSON-RPC request")

        req_id = req.get("id")
        method = req.get("method")
        params = req.get("params") or {}

        # Notifications (no id) require no response
        if method == "notifications/initialized":
            return None

        if method == "initialize":
            return self._ok(
                req_id,
                {
                    "protocolVersion": MCP_PROTOCOL_VERSION,
                    "capabilities": {"tools": {"listChanged": False}},
                    "serverInfo": {
                        "name": APP_ID,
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
            return self._handle_tool_call(req_id, params)

        return self._error(req_id, -32601, f"Method not found: {method}")

    def _handle_tool_call(self, req_id: Any, params: Dict[str, Any]) -> Dict[str, Any]:
        name = params.get("name")
        args = params.get("arguments") or {}
        if not isinstance(args, dict):
            return self._error(req_id, -32602, "Tool arguments must be an object")

        try:
            if name == "list_tunnels":
                include_live = bool(args.get("include_live", True))
                tunnels = self.manager.list_tunnels(include_live=include_live)
                payload = {
                    "is_admin": self.manager.is_admin(),
                    "count": len(tunnels),
                    "active_count": sum(1 for t in tunnels if t.active),
                    "tunnels": [t.to_dict(include_private=False) for t in tunnels],
                }
                return self._tool_result(req_id, payload)

            if name == "get_tunnel_config":
                t_name = str(args.get("name") or "").strip()
                if not t_name:
                    return self._tool_result(req_id, {"error": "Missing required argument: name"}, is_error=True)
                include_private = bool(args.get("include_private", False))
                rec = self.manager.get_tunnel(t_name, include_live=True)
                if rec is None:
                    return self._tool_result(req_id, {"error": f"Tunnel '{t_name}' not found."}, is_error=True)
                payload = rec.to_dict(include_private=include_private)
                if include_private and rec.config_text is not None:
                    payload["raw_config"] = rec.config_text
                return self._tool_result(req_id, payload)

            if name == "generate_keypair":
                include_psk = bool(args.get("include_psk", False))
                kp = generate_keypair(include_psk=include_psk)
                self.manager.event_log.append(
                    f"MCP üzerinden X25519 anahtar çifti üretildi ({kp['method']})",
                    level="INFO",
                    tunnel="-",
                )
                return self._tool_result(req_id, kp)

            if name == "validate_config":
                cfg_text = args.get("config_text")
                cfg_path = args.get("path")
                if cfg_text is None and cfg_path:
                    p = Path(str(cfg_path))
                    if not p.is_file():
                        return self._tool_result(req_id, {"error": f"File not found: {p}"}, is_error=True)
                    cfg_text = p.read_text(encoding="utf-8")
                if not isinstance(cfg_text, str):
                    return self._tool_result(
                        req_id,
                        {"error": "Provide either 'config_text' or 'path'."},
                        is_error=True,
                    )
                parsed = parse_and_validate_config(cfg_text)
                return self._tool_result(req_id, parsed.to_dict(include_private=False))

            if name == "live_status":
                t_name = args.get("name")
                status = self.manager.live_status(tunnel_name=str(t_name) if t_name else None)
                return self._tool_result(req_id, status)

            if name == "activate_tunnel":
                t_name = str(args.get("name") or "").strip()
                if not t_name:
                    return self._tool_result(req_id, {"error": "Missing required argument: name"}, is_error=True)
                if not args.get("approved", False):
                    return self._tool_result(
                        req_id,
                        {
                            "ok": False,
                            "requires_approval": True,
                            "tunnel": t_name,
                            "error": (
                                "Action 'activate_tunnel' requires explicit approval. "
                                "Re-invoke with approved=true after user confirmation."
                            ),
                        },
                        is_error=True,
                    )
                res = self.manager.activate_tunnel(t_name)
                return self._tool_result(req_id, res, is_error=not res.get("ok", False))

            if name == "deactivate_tunnel":
                t_name = str(args.get("name") or "").strip()
                if not t_name:
                    return self._tool_result(req_id, {"error": "Missing required argument: name"}, is_error=True)
                if not args.get("approved", False):
                    return self._tool_result(
                        req_id,
                        {
                            "ok": False,
                            "requires_approval": True,
                            "tunnel": t_name,
                            "error": (
                                "Action 'deactivate_tunnel' requires explicit approval. "
                                "Re-invoke with approved=true after user confirmation."
                            ),
                        },
                        is_error=True,
                    )
                res = self.manager.deactivate_tunnel(t_name)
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
# CLI Argument Parser & Printers
# ---------------------------------------------------------------------------


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="curocx-wireguard",
        description="CurocX TunnelGuard — Windows WireGuard VPN Tunnel Manager CLI + MCP",
    )
    parser.add_argument(
        "--data-dir",
        default=None,
        help="Optional data directory (defaults to ./data next to core.py).",
    )
    parser.add_argument(
        "--mcp",
        action="store_true",
        help="Start JSON-RPC 2.0 MCP server over stdio.",
    )
    sub = parser.add_subparsers(dest="command")

    p_list = sub.add_parser("list", help="List managed tunnels and discovered Windows WireGuard services.")
    p_list.add_argument("--json", action="store_true", help="Output JSON.")

    p_show = sub.add_parser("show", help="Show tunnel configuration and live status.")
    p_show.add_argument("name", help="Tunnel name.")
    p_show.add_argument("--include-private", action="store_true", help="Show PrivateKey/PresharedKey.")
    p_show.add_argument("--json", action="store_true", help="Output JSON.")

    p_gen = sub.add_parser("genkey", help="Generate a real Curve25519 / X25519 WireGuard keypair.")
    p_gen.add_argument("--psk", action="store_true", help="Also generate a 256-bit PresharedKey.")
    p_gen.add_argument("--json", action="store_true", help="Output JSON.")

    p_create = sub.add_parser("create", help="Create a new tunnel in data/tunnels/ with real generated keys.")
    p_create.add_argument("name", help="Tunnel name (1-32 chars, alphanumeric/_=+.-).")
    p_create.add_argument("--address", default="10.66.66.10/32", help="Interface CIDR address.")
    p_create.add_argument("--dns", default="1.1.1.1", help="Interface DNS servers.")
    p_create.add_argument("--mtu", type=int, default=1420, help="Interface MTU (0 to omit).")
    p_create.add_argument("--peer-pubkey", default="", help="Optional Peer PublicKey.")
    p_create.add_argument("--endpoint", default="", help="Optional Peer Endpoint (host:port).")
    p_create.add_argument("--allowed-ips", default="0.0.0.0/0, ::/0", help="Peer AllowedIPs.")
    p_create.add_argument("--keepalive", type=int, default=25, help="Peer PersistentKeepalive seconds.")
    p_create.add_argument("--psk", action="store_true", help="Generate a PresharedKey for the peer.")
    p_create.add_argument("--overwrite", action="store_true", help="Overwrite if tunnel already exists.")
    p_create.add_argument("--json", action="store_true", help="Output JSON.")

    p_imp = sub.add_parser("import", help="Import a .conf file or .zip archive of .conf files.")
    p_imp.add_argument("path", help="Path to .conf or .zip file.")
    p_imp.add_argument("--overwrite", action="store_true", help="Overwrite existing tunnels.")
    p_imp.add_argument("--json", action="store_true", help="Output JSON.")

    p_exp = sub.add_parser("export-zip", help="Export all managed tunnels to a .zip archive.")
    p_exp.add_argument("path", help="Destination .zip path.")
    p_exp.add_argument("--json", action="store_true", help="Output JSON.")

    p_val = sub.add_parser("validate", help="Parse and validate a WireGuard .conf file.")
    p_val.add_argument("path", help="Path to .conf file.")
    p_val.add_argument("--json", action="store_true", help="Output JSON.")

    p_stat = sub.add_parser("status", help="Show live WireGuard status (services, wg.exe, OS adapters).")
    p_stat.add_argument("name", nargs="?", default=None, help="Optional tunnel name.")
    p_stat.add_argument("--json", action="store_true", help="Output JSON.")

    p_act = sub.add_parser("activate", help="Activate a tunnel via wireguard.exe /installtunnelservice.")
    p_act.add_argument("name", help="Tunnel name.")
    p_act.add_argument("--json", action="store_true", help="Output JSON.")

    p_deact = sub.add_parser("deactivate", help="Deactivate a tunnel via wireguard.exe /uninstalltunnelservice.")
    p_deact.add_argument("name", help="Tunnel name.")
    p_deact.add_argument("--json", action="store_true", help="Output JSON.")

    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    manager = WireGuardManager(data_dir=args.data_dir)

    if args.mcp:
        server = WireGuardMCPServer(manager)
        return server.serve_stdio()

    if args.command == "list":
        tunnels = manager.list_tunnels(include_live=True)
        if args.json:
            print(json.dumps([t.to_dict(include_private=False) for t in tunnels], indent=2, ensure_ascii=False))
            return 0
        if not tunnels:
            print("Kayıtlı veya çalışan WireGuard tüneli bulunamadı.")
            return 0
        print(f"{'NAME':<24} {'STATE':<12} {'SOURCE':<16} {'ADDRESS':<22} {'RX / TX'}")
        print("-" * 92)
        for t in tunnels:
            addrs = []
            if t.parsed and t.parsed.interface and t.parsed.interface.addresses:
                addrs = t.parsed.interface.addresses
            elif t.live_adapter and t.live_adapter.ipv4_addrs:
                addrs = t.live_adapter.ipv4_addrs
            addr_s = ", ".join(addrs)[:21] if addrs else "—"
            rx_tx = "—"
            if t.live_wg and not t.live_wg.permission_denied:
                rx_tx = f"{format_bytes(t.live_wg.total_rx)} / {format_bytes(t.live_wg.total_tx)}"
            elif t.live_adapter and t.live_adapter.rx_bytes is not None:
                rx_tx = f"{format_bytes(t.live_adapter.rx_bytes)} / {format_bytes(t.live_adapter.tx_bytes)} (OS)"
            print(f"{t.name[:23]:<24} {t.status_label:<12} {t.source:<16} {addr_s:<22} {rx_tx}")
        print(f"\nToplam: {len(tunnels)} | Aktif: {sum(1 for t in tunnels if t.active)} | Yönetici: {'Evet' if manager.is_admin() else 'Hayır'}")
        return 0

    if args.command == "show":
        rec = manager.get_tunnel(args.name, include_live=True)
        if rec is None:
            err = {"error": f"'{args.name}' adlı tünel bulunamadı."}
            print(json.dumps(err, ensure_ascii=False) if args.json else err["error"], file=sys.stderr)
            return 1
        if args.json:
            print(json.dumps(rec.to_dict(include_private=args.include_private), indent=2, ensure_ascii=False))
            return 0
        print(f"Tünel     : {rec.name}")
        print(f"Durum     : {rec.status_label} ({rec.source})")
        print(f"Dosya     : {rec.effective_config_path or '—'}")
        if rec.parsed and rec.parsed.interface:
            iface = rec.parsed.interface
            print(f"PublicKey : {iface.public_key or '—'}")
            if args.include_private:
                print(f"PrivateKey: {iface.private_key or '—'}")
            print(f"Addresses : {', '.join(iface.addresses) or '—'}")
            print(f"DNS       : {', '.join(iface.dns) or '—'}")
            print(f"MTU       : {iface.mtu or '—'}")
            print(f"KillSwitch: {'Aktif' if rec.parsed.kill_switch_enabled else 'Kapalı'}")
            for i, peer in enumerate(rec.parsed.peers, start=1):
                print(f"\n[Peer #{i}]")
                print(f"  PublicKey : {peer.public_key}")
                print(f"  Endpoint  : {peer.endpoint or '—'}")
                print(f"  AllowedIPs: {', '.join(peer.allowed_ips) or '—'}")
                print(f"  Keepalive : {peer.persistent_keepalive if peer.persistent_keepalive is not None else '—'}")
        if rec.live_adapter:
            ad = rec.live_adapter
            print(f"\n[Canlı OS Adaptörü: {ad.interface_name}]")
            print(f"  Durum     : {'Up' if ad.is_up else 'Down'} | MTU: {ad.mtu}")
            print(f"  IPv4      : {', '.join(ad.ipv4_addrs) or '—'}")
            print(f"  Transfer  : RX {format_bytes(ad.rx_bytes)} / TX {format_bytes(ad.tx_bytes)}")
        if rec.live_wg:
            if rec.live_wg.permission_denied:
                print(f"\n[wg.exe]   : {rec.live_wg.error}")
            else:
                for i, p in enumerate(rec.live_wg.peers, start=1):
                    print(f"\n[Canlı Peer #{i}]")
                    print(f"  Endpoint  : {p.endpoint or '—'}")
                    print(f"  Handshake : {format_handshake_age(p.latest_handshake)}")
                    print(f"  Transfer  : RX {format_bytes(p.transfer_rx)} / TX {format_bytes(p.transfer_tx)}")
        return 0

    if args.command == "genkey":
        kp = generate_keypair(include_psk=args.psk)
        if args.json:
            print(json.dumps(kp, indent=2, ensure_ascii=False))
        else:
            print(f"PrivateKey  : {kp['private_key']}")
            print(f"PublicKey   : {kp['public_key']}")
            if "preshared_key" in kp:
                print(f"PresharedKey: {kp['preshared_key']}")
            print(f"Method      : {kp['method']}")
        return 0

    if args.command == "create":
        cfg_text, kp = build_client_template_config(
            address=args.address,
            dns=args.dns,
            mtu=args.mtu if args.mtu > 0 else None,
            peer_public_key=args.peer_pubkey,
            endpoint=args.endpoint,
            allowed_ips=args.allowed_ips,
            persistent_keepalive=args.keepalive,
            include_psk=args.psk,
        )
        try:
            rec = manager.create_tunnel(args.name, cfg_text, overwrite=args.overwrite)
        except Exception as exc:
            out = {"ok": False, "error": str(exc)}
            print(json.dumps(out, ensure_ascii=False) if args.json else f"Hata: {exc}", file=sys.stderr)
            return 1
        out = {
            "ok": True,
            "name": rec.name,
            "path": rec.managed_path,
            "public_key": kp["public_key"],
            "method": kp["method"],
        }
        if args.json:
            print(json.dumps(out, indent=2, ensure_ascii=False))
        else:
            print(f"Tünel oluşturuldu: {rec.name} -> {rec.managed_path}")
            print(f"PublicKey        : {kp['public_key']}")
        return 0

    if args.command == "import":
        try:
            res = manager.import_tunnel_file(args.path, overwrite=args.overwrite)
        except Exception as exc:
            out = {"ok": False, "error": str(exc)}
            print(json.dumps(out, ensure_ascii=False) if args.json else f"Hata: {exc}", file=sys.stderr)
            return 1
        if args.json:
            print(json.dumps(res, indent=2, ensure_ascii=False))
        else:
            print(f"İçe aktarılan: {len(res['imported'])} | Atlanan: {len(res['skipped'])} | Hata: {len(res['errors'])}")
            for name in res["imported"]:
                print(f"  + {name}")
            for err in res["errors"]:
                print(f"  ! {err['file']}: {err['error']}")
        return 0 if not res["errors"] else 1

    if args.command == "export-zip":
        res = manager.export_all_tunnels_zip(args.path)
        if args.json:
            print(json.dumps(res, indent=2, ensure_ascii=False))
        else:
            print(f"{res['count']} tünel dışa aktarıldı: {res['path']}")
        return 0

    if args.command == "validate":
        p = Path(args.path)
        if not p.is_file():
            msg = f"Dosya bulunamadı: {p}"
            print(json.dumps({"valid": False, "error": msg}, ensure_ascii=False) if args.json else msg, file=sys.stderr)
            return 1
        parsed = parse_and_validate_config(p.read_text(encoding="utf-8"))
        if args.json:
            print(json.dumps(parsed.to_dict(include_private=False), indent=2, ensure_ascii=False))
        else:
            print(f"Dosya   : {p}")
            print(f"Geçerli : {'Evet' if parsed.valid else 'Hayır'} (Hata: {len(parsed.errors)}, Uyarı: {len(parsed.warnings)})")
            if parsed.interface:
                print(f"PubKey  : {parsed.interface.public_key or '—'}")
                print(f"Peers   : {len(parsed.peers)} | KillSwitch: {'Aktif' if parsed.kill_switch_enabled else 'Kapalı'}")
            for issue in parsed.issues:
                print(f"  [{issue.severity.upper()}] Satır {issue.line} ({issue.section}/{issue.field or '-'}): {issue.message}")
        return 0 if parsed.valid else 1

    if args.command == "status":
        st = manager.live_status(tunnel_name=args.name)
        if args.json:
            print(json.dumps(st, indent=2, ensure_ascii=False))
        else:
            print(f"{st['app']} v{st['version']} | {st['wg_version']} | Admin: {'Evet' if st['is_admin'] else 'Hayır'}")
            print(f"Tüneller: {st['total_tunnels']} | Aktif: {st['active_tunnels']}")
            if st["wg_permission_denied"]:
                print("Not: wg.exe peer el sıkışma detayları için Yönetici yetkisi gerekir.")
            for t in st["tunnels"]:
                print(f"\n• {t['name']} [{t['status_label']}] ({t['source']})")
                ad = t.get("live_adapter")
                if ad:
                    print(f"  Adaptör: {'Up' if ad['is_up'] else 'Down'} | IP: {', '.join(ad['ipv4_addrs']) or '—'} | RX {ad['rx_bytes_str']} / TX {ad['tx_bytes_str']}")
                wg = t.get("live_wg")
                if wg and not wg.get("permission_denied"):
                    for p in wg.get("peers", []):
                        print(f"  Peer   : {p['public_key'][:16]}... | EP: {p['endpoint'] or '—'} | HS: {p['latest_handshake_age']} | RX {p['transfer_rx_str']} / TX {p['transfer_tx_str']}")
        return 0

    if args.command == "activate":
        res = manager.activate_tunnel(args.name)
        if args.json:
            print(json.dumps(res, indent=2, ensure_ascii=False))
        else:
            print(f"Etkinleştirildi: {res['tunnel']}" if res.get("ok") else f"Hata: {res.get('error')}")
        return 0 if res.get("ok") else 1

    if args.command == "deactivate":
        res = manager.deactivate_tunnel(args.name)
        if args.json:
            print(json.dumps(res, indent=2, ensure_ascii=False))
        else:
            print(f"Devre dışı bırakıldı: {res['tunnel']}" if res.get("ok") else f"Hata: {res.get('error')}")
        return 0 if res.get("ok") else 1

    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
