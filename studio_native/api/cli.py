"""
CurocX API Studio — CLI & MCP Server
====================================
Full command-line interface and JSON-RPC 2.0 stdio MCP Server built on `core.py`
(zero Qt dependencies).

Usage examples:
  python cli.py send https://example.com -X GET -H "Accept: application/json"
  python cli.py collections list
  python cli.py env create Prod
  python cli.py env set Prod base_url https://api.example.com
  python cli.py history list --limit 20
  python cli.py import-curl "curl -X POST https://api.example.com/items -d '{\"a\":1}'"
  python cli.py export-curl <request_id>
  python cli.py run-collection <collection_id_or_name> --env Prod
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
    ApiRequest,
    ApiStudioEngine,
    AuthConfig,
    BodyConfig,
    RequestSettings,
    export_curl,
    export_postman_v21,
    format_size,
    import_curl,
    import_postman_v21,
    introspect_graphql,
)
else:
    from core import (
    ApiRequest,
    ApiStudioEngine,
    AuthConfig,
    BodyConfig,
    RequestSettings,
    export_curl,
    export_postman_v21,
    format_size,
    import_curl,
    import_postman_v21,
    introspect_graphql,
)


# =============================================================================
# MCP Server (JSON-RPC 2.0 over stdio)
# =============================================================================

MCP_TOOLS: List[Dict[str, Any]] = [
    {
        "name": "send_http_request",
        "description": "Execute a real HTTP/REST request over the network with optional auth, headers, query params, body, environment variable substitution ({{var}}), and test assertions.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "url": {"type": "string", "description": "Target URL (supports {{var}} placeholders)."},
                "method": {
                    "type": "string",
                    "enum": ["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"],
                    "default": "GET",
                },
                "headers": {"type": "object", "description": "Key-value map of HTTP headers."},
                "params": {"type": "object", "description": "Key-value map of query parameters."},
                "body": {"type": "string", "description": "Raw request body string (JSON/XML/Text)."},
                "body_mode": {
                    "type": "string",
                    "enum": ["none", "raw", "urlencoded", "form-data", "binary", "graphql"],
                    "default": "none",
                },
                "raw_type": {
                    "type": "string",
                    "enum": ["json", "text", "xml", "html", "javascript"],
                    "default": "json",
                },
                "auth": {
                    "type": "object",
                    "description": "Auth config: {type: none|bearer|basic|apikey|digest|oauth2, bearer_token, username, password, api_key_name, api_key_value, api_key_in}.",
                },
                "env_name": {"type": "string", "description": "Environment name or ID for {{var}} substitution."},
                "assertions": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Declarative test assertion lines (e.g. 'status == 200', 'time < 500', 'json.ok == true').",
                },
                "timeout_ms": {"type": "integer", "default": 30000},
                "verify_ssl": {"type": "boolean", "default": True},
                "follow_redirects": {"type": "boolean", "default": True},
            },
            "required": ["url"],
        },
    },
    {
        "name": "send_graphql_request",
        "description": "Execute a real GraphQL query/mutation or run GraphQL schema introspection against an endpoint.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "url": {"type": "string"},
                "query": {"type": "string"},
                "variables": {"type": "object"},
                "headers": {"type": "object"},
                "auth": {"type": "object"},
                "introspect": {"type": "boolean", "default": False},
                "env_name": {"type": "string"},
                "verify_ssl": {"type": "boolean", "default": True},
            },
            "required": ["url"],
        },
    },
    {
        "name": "send_grpc_request",
        "description": "Execute a real gRPC unary request over HTTP/2 with 5-byte length-prefixed framing and metadata headers.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "url": {"type": "string", "description": "gRPC server base URL (e.g. https://host:443)."},
                "service_method": {"type": "string", "description": "Service and method path (e.g. /package.Service/Method)."},
                "payload": {"type": "string", "default": ""},
                "payload_format": {"type": "string", "enum": ["utf8", "hex"], "default": "utf8"},
                "metadata": {"type": "object"},
                "env_name": {"type": "string"},
                "verify_ssl": {"type": "boolean", "default": True},
            },
            "required": ["url", "service_method"],
        },
    },
    {
        "name": "list_collections",
        "description": "List all locally saved API collections and their requests.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "create_collection",
        "description": "Create a new local API collection in SQLite.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "description": {"type": "string", "default": ""},
            },
            "required": ["name"],
        },
    },
    {
        "name": "save_request",
        "description": "Save an API request definition into a local collection.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "collection_id": {"type": "string"},
                "name": {"type": "string"},
                "method": {"type": "string", "default": "GET"},
                "url": {"type": "string"},
                "headers": {"type": "object"},
                "params": {"type": "object"},
                "body": {"type": "string"},
                "body_mode": {"type": "string", "default": "none"},
                "auth": {"type": "object"},
                "tests": {"type": "string", "default": ""},
            },
            "required": ["collection_id", "name", "url"],
        },
    },
    {
        "name": "run_collection",
        "description": "Execute all requests in a collection sequentially over real sockets and return a pass/fail assertion report.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "collection": {"type": "string", "description": "Collection ID or name."},
                "env_name": {"type": "string", "description": "Optional environment ID or name."},
            },
            "required": ["collection"],
        },
    },
    {
        "name": "list_environments",
        "description": "List all local environments and their {{var}} key-value maps.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "set_env_variable",
        "description": "Set a variable inside a local environment (auto-creates the environment if needed).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "env_name": {"type": "string"},
                "key": {"type": "string"},
                "value": {"type": "string"},
                "activate": {"type": "boolean", "default": False},
            },
            "required": ["env_name", "key", "value"],
        },
    },
    {
        "name": "list_history",
        "description": "Inspect recent real request execution history from SQLite.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "limit": {"type": "integer", "default": 25},
            },
        },
    },
    {
        "name": "import_curl",
        "description": "Parse a cURL command into a structured ApiRequest, optionally saving or executing it.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "curl": {"type": "string"},
                "collection_id": {"type": "string"},
                "execute": {"type": "boolean", "default": False},
                "env_name": {"type": "string"},
            },
            "required": ["curl"],
        },
    },
    {
        "name": "export_curl",
        "description": "Export a saved request by ID (or ad-hoc request fields) to a runnable cURL command.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "request_id": {"type": "string"},
                "url": {"type": "string"},
                "method": {"type": "string", "default": "GET"},
                "headers": {"type": "object"},
                "body": {"type": "string"},
                "env_name": {"type": "string"},
            },
        },
    },
    {
        "name": "import_postman_collection",
        "description": "Import a Postman Collection v2.1 JSON string into local SQLite storage.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "collection_json": {"type": "string"},
            },
            "required": ["collection_json"],
        },
    },
    {
        "name": "export_postman_collection",
        "description": "Export a local collection to Postman Collection v2.1 JSON.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "collection": {"type": "string", "description": "Collection ID or name."},
            },
            "required": ["collection"],
        },
    },
]


def _dict_to_kv_list(d: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    if not d:
        return []
    return [{"key": str(k), "value": str(v), "enabled": True, "description": ""} for k, v in d.items()]


def handle_mcp_tool_call(engine: ApiStudioEngine, tool_name: str, args: Dict[str, Any]) -> Dict[str, Any]:
    if tool_name == "send_http_request":
        body_str = args.get("body", "")
        body_mode = args.get("body_mode") or ("raw" if body_str else "none")
        req = ApiRequest(
            name=args.get("name") or f"{args.get('method', 'GET')} {args['url']}",
            protocol="http",
            method=str(args.get("method", "GET")).upper(),
            url=str(args["url"]),
            headers=_dict_to_kv_list(args.get("headers")),
            params=_dict_to_kv_list(args.get("params")),
            auth=AuthConfig.from_dict(args.get("auth")),
            body=BodyConfig(
                mode=body_mode,
                raw=str(body_str),
                raw_type=str(args.get("raw_type", "json")),
            ),
            settings=RequestSettings(
                timeout_ms=int(args.get("timeout_ms", 30000)),
                verify_ssl=bool(args.get("verify_ssl", True)),
                follow_redirects=bool(args.get("follow_redirects", True)),
            ),
            tests="\n".join(args.get("assertions") or []),
        )
        resp = engine.send(req, env_id_or_name=args.get("env_name"))
        return resp.to_dict()

    if tool_name == "send_graphql_request":
        variables = engine.get_variables(args.get("env_name"))
        if args.get("introspect"):
            return introspect_graphql(
                url=str(args["url"]),
                headers=_dict_to_kv_list(args.get("headers")),
                auth=AuthConfig.from_dict(args.get("auth")),
                settings=RequestSettings(verify_ssl=bool(args.get("verify_ssl", True))),
                variables=variables,
            )
        req = ApiRequest(
            name=f"GraphQL {args['url']}",
            protocol="graphql",
            method="POST",
            url=str(args["url"]),
            headers=_dict_to_kv_list(args.get("headers")),
            auth=AuthConfig.from_dict(args.get("auth")),
            body=BodyConfig(
                mode="graphql",
                graphql_query=str(args.get("query", "")),
                graphql_variables=json.dumps(args.get("variables") or {}),
            ),
            settings=RequestSettings(verify_ssl=bool(args.get("verify_ssl", True))),
        )
        return engine.send(req, env_id_or_name=args.get("env_name")).to_dict()

    if tool_name == "send_grpc_request":
        req = ApiRequest(
            name=f"gRPC {args['service_method']}",
            protocol="grpc",
            method="gRPC",
            url=str(args["url"]),
            headers=_dict_to_kv_list(args.get("metadata")),
            body=BodyConfig(mode="raw", raw=str(args.get("payload", ""))),
            settings=RequestSettings(http2=True, verify_ssl=bool(args.get("verify_ssl", True))),
            extra={
                "service_method": str(args["service_method"]),
                "payload_format": str(args.get("payload_format", "utf8")),
            },
        )
        return engine.send(req, env_id_or_name=args.get("env_name")).to_dict()

    if tool_name == "list_collections":
        return {"collections": engine.store.list_collections()}

    if tool_name == "create_collection":
        return engine.store.create_collection(str(args["name"]), str(args.get("description", "")))

    if tool_name == "save_request":
        col = engine.store.get_collection(str(args["collection_id"]))
        if not col:
            raise ValueError(f"Collection not found: {args['collection_id']}")
        body_str = args.get("body", "")
        bmode = args.get("body_mode") or ("raw" if body_str else "none")
        req = ApiRequest(
            name=str(args["name"]),
            method=str(args.get("method", "GET")).upper(),
            url=str(args["url"]),
            headers=_dict_to_kv_list(args.get("headers")),
            params=_dict_to_kv_list(args.get("params")),
            auth=AuthConfig.from_dict(args.get("auth")),
            body=BodyConfig(mode=bmode, raw=str(body_str)),
            tests=str(args.get("tests", "")),
        )
        return engine.store.save_request(req, col["id"])

    if tool_name == "run_collection":
        return engine.run_collection(str(args["collection"]), env_id_or_name=args.get("env_name"))

    if tool_name == "list_environments":
        return {"environments": engine.store.list_environments()}

    if tool_name == "set_env_variable":
        env = engine.store.set_environment_variable(str(args["env_name"]), str(args["key"]), str(args["value"]))
        if args.get("activate"):
            engine.store.set_active_environment(env["id"])
            env = engine.store.get_environment(env["id"]) or env
        return env

    if tool_name == "list_history":
        return {"history": engine.store.list_history(limit=int(args.get("limit", 25)))}

    if tool_name == "import_curl":
        req = import_curl(str(args["curl"]))
        out: Dict[str, Any] = {"request": req.to_dict()}
        if args.get("collection_id"):
            col = engine.store.get_collection(str(args["collection_id"]))
            if not col:
                raise ValueError(f"Collection not found: {args['collection_id']}")
            out["saved"] = engine.store.save_request(req, col["id"])
        if args.get("execute"):
            out["response"] = engine.send(req, env_id_or_name=args.get("env_name")).to_dict()
        return out

    if tool_name == "export_curl":
        variables = engine.get_variables(args.get("env_name"))
        if args.get("request_id"):
            rdict = engine.store.get_request(str(args["request_id"]))
            if not rdict:
                raise ValueError(f"Request not found: {args['request_id']}")
            req = ApiRequest.from_dict(rdict)
        else:
            body_str = args.get("body", "")
            req = ApiRequest(
                method=str(args.get("method", "GET")).upper(),
                url=str(args.get("url", "")),
                headers=_dict_to_kv_list(args.get("headers")),
                body=BodyConfig(mode="raw" if body_str else "none", raw=str(body_str)),
            )
        return {"curl": export_curl(req, variables)}

    if tool_name == "import_postman_collection":
        return import_postman_v21(str(args["collection_json"]), store=engine.store)

    if tool_name == "export_postman_collection":
        return export_postman_v21(str(args["collection"]), store=engine.store)

    raise ValueError(f"Unknown MCP tool: {tool_name}")


def run_mcp_server(db_path: Optional[str] = None) -> int:
    """Run JSON-RPC 2.0 MCP server over stdin/stdout (newline-delimited JSON)."""
    engine = ApiStudioEngine(db_path=db_path)

    def _send(payload: Dict[str, Any]) -> None:
        sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
        sys.stdout.flush()

    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        req_id: Any = None
        try:
            msg = json.loads(line)
            req_id = msg.get("id")
            method = msg.get("method", "")
            params = msg.get("params") or {}

            if method == "initialize":
                _send({
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "protocolVersion": "2024-11-05",
                        "capabilities": {"tools": {}},
                        "serverInfo": {"name": "curocx-api-studio", "version": "1.0.0"},
                    },
                })
            elif method in ("notifications/initialized", "initialized"):
                # Notification: no response required
                continue
            elif method == "ping":
                _send({"jsonrpc": "2.0", "id": req_id, "result": {}})
            elif method == "tools/list":
                _send({"jsonrpc": "2.0", "id": req_id, "result": {"tools": MCP_TOOLS}})
            elif method == "tools/call":
                tool_name = params.get("name", "")
                tool_args = params.get("arguments") or {}
                try:
                    result = handle_mcp_tool_call(engine, tool_name, tool_args)
                    _send({
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "result": {
                            "content": [{"type": "text", "text": json.dumps(result, indent=2, ensure_ascii=False)}],
                            "isError": False,
                        },
                    })
                except Exception as exc:
                    _send({
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "result": {
                            "content": [{"type": "text", "text": json.dumps({"error": str(exc)})}],
                            "isError": True,
                        },
                    })
            else:
                if req_id is not None:
                    _send({
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "error": {"code": -32601, "message": f"Method not found: {method}"},
                    })
        except json.JSONDecodeError as exc:
            _send({
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32700, "message": f"Parse error: {exc}"},
            })
        except Exception as exc:
            if req_id is not None:
                _send({
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32603, "message": f"Internal error: {exc}"},
                })
    return 0


# =============================================================================
# CLI Subcommands
# =============================================================================


def _print_json(obj: Any) -> None:
    print(json.dumps(obj, indent=2, ensure_ascii=False))


def cmd_send(args: argparse.Namespace, engine: ApiStudioEngine) -> int:
    headers: List[Dict[str, Any]] = []
    for h in args.header or []:
        if ":" in h:
            k, v = h.split(":", 1)
            headers.append({"key": k.strip(), "value": v.strip(), "enabled": True})

    params: List[Dict[str, Any]] = []
    for p in args.param or []:
        if "=" in p:
            k, v = p.split("=", 1)
            params.append({"key": k.strip(), "value": v.strip(), "enabled": True})

    auth = AuthConfig()
    if args.bearer:
        auth = AuthConfig(type="bearer", bearer_token=args.bearer)
    elif args.basic:
        u, _, pw = args.basic.partition(":")
        auth = AuthConfig(type="basic", username=u, password=pw)
    elif args.digest:
        u, _, pw = args.digest.partition(":")
        auth = AuthConfig(type="digest", username=u, password=pw)
    elif args.api_key:
        ak, _, av = args.api_key.partition(":")
        auth = AuthConfig(type="apikey", api_key_name=ak.strip(), api_key_value=av.strip(), api_key_in=args.api_key_in)

    body = BodyConfig()
    if args.form:
        rows = []
        for item in args.form:
            k, _, v = item.partition("=")
            if v.startswith("@"):
                rows.append({"key": k, "value": v[1:], "type": "file", "enabled": True})
            else:
                rows.append({"key": k, "value": v, "type": "text", "enabled": True})
        body = BodyConfig(mode="form-data", form_data=rows)
    elif args.data is not None:
        body = BodyConfig(mode="raw", raw=args.data, raw_type=args.raw_type)

    req = ApiRequest(
        name=f"{args.method.upper()} {args.url}",
        protocol="http",
        method=args.method.upper(),
        url=args.url,
        headers=headers,
        params=params,
        auth=auth,
        body=body,
        settings=RequestSettings(
            timeout_ms=args.timeout,
            verify_ssl=not args.no_verify,
            follow_redirects=not args.no_redirects,
            http2=not args.http1,
        ),
        tests="\n".join(args.assertions or []),
    )
    resp = engine.send(req, env_id_or_name=args.env)
    if args.json:
        _print_json(resp.to_dict())
    else:
        if resp.error:
            print(f"ERROR: {resp.error}", file=sys.stderr)
            return 1
        print(f"{resp.http_version} {resp.status_code} {resp.reason}  |  {resp.elapsed_ms:.1f} ms  |  {format_size(resp.size_bytes)}")
        if args.show_headers:
            print("--- Headers ---")
            for k, v in resp.headers_list:
                print(f"  {k}: {v}")
        print("--- Body ---")
        print(resp.body_pretty)
        if resp.assertion_results:
            print("--- Assertions ---")
            for a in resp.assertion_results:
                tag = "PASS" if a["passed"] else "FAIL"
                print(f"  [{tag}] {a['name']} ({a['message']})")
    failed_assertions = any(not a["passed"] for a in resp.assertion_results)
    return 0 if (not resp.error and not failed_assertions) else 1


def cmd_collections(args: argparse.Namespace, engine: ApiStudioEngine) -> int:
    action = args.col_action
    if action == "list":
        cols = engine.store.list_collections()
        if args.json:
            _print_json(cols)
        else:
            if not cols:
                print("No collections found.")
            for c in cols:
                print(f"{c['id']}  {c['name']}  ({len(c['requests'])} requests)")
        return 0
    if action == "create":
        col = engine.store.create_collection(args.name, args.description or "")
        _print_json(col)
        return 0
    if action == "show":
        col = engine.store.get_collection(args.target)
        if not col:
            print(f"Collection not found: {args.target}", file=sys.stderr)
            return 1
        _print_json(col)
        return 0
    if action == "delete":
        col = engine.store.get_collection(args.target)
        if not col or not engine.store.delete_collection(col["id"]):
            print(f"Collection not found: {args.target}", file=sys.stderr)
            return 1
        print(f"Deleted collection {col['id']} ({col['name']})")
        return 0
    if action == "export":
        exported = export_postman_v21(args.target, engine.store)
        if args.output:
            Path(args.output).write_text(json.dumps(exported, indent=2, ensure_ascii=False), encoding="utf-8")
            print(f"Exported Postman v2.1 collection to {args.output}")
        else:
            _print_json(exported)
        return 0
    if action == "import":
        raw = Path(args.file).read_text(encoding="utf-8")
        col = import_postman_v21(raw, store=engine.store)
        _print_json(col)
        return 0
    return 1


def cmd_env(args: argparse.Namespace, engine: ApiStudioEngine) -> int:
    action = args.env_action
    if action == "list":
        envs = engine.store.list_environments()
        if args.json:
            _print_json(envs)
        else:
            if not envs:
                print("No environments found.")
            for e in envs:
                star = "*" if e["is_active"] else " "
                print(f"[{star}] {e['id']}  {e['name']}  ({len(e['variables'])} vars)")
        return 0
    if action == "create":
        env = engine.store.create_environment(args.name, activate=args.activate)
        _print_json(env)
        return 0
    if action == "set":
        env = engine.store.set_environment_variable(args.env_name, args.key, args.value)
        _print_json(env)
        return 0
    if action == "unset":
        env = engine.store.unset_environment_variable(args.env_name, args.key)
        if not env:
            print(f"Environment not found: {args.env_name}", file=sys.stderr)
            return 1
        _print_json(env)
        return 0
    if action == "activate":
        ok = engine.store.set_active_environment(None if args.env_name.lower() == "none" else args.env_name)
        if not ok:
            print(f"Environment not found: {args.env_name}", file=sys.stderr)
            return 1
        print(f"Active environment set to: {args.env_name}")
        return 0
    if action == "show":
        env = engine.store.get_environment(args.env_name)
        if not env:
            print(f"Environment not found: {args.env_name}", file=sys.stderr)
            return 1
        _print_json(env)
        return 0
    if action == "delete":
        if not engine.store.delete_environment(args.env_name):
            print(f"Environment not found: {args.env_name}", file=sys.stderr)
            return 1
        print(f"Deleted environment: {args.env_name}")
        return 0
    return 1


def cmd_history(args: argparse.Namespace, engine: ApiStudioEngine) -> int:
    action = args.his_action
    if action == "list":
        rows = engine.store.list_history(limit=args.limit)
        if args.json:
            _print_json(rows)
        else:
            if not rows:
                print("History is empty.")
            for r in rows:
                print(
                    f"{r['id']}  {r['timestamp']}  {r['method']:<6}  [{r['status_code']}]  {r['elapsed_ms']:>6.1f}ms  {r['url']}"
                )
        return 0
    if action == "show":
        item = engine.store.get_history_item(args.id)
        if not item:
            print(f"History entry not found: {args.id}", file=sys.stderr)
            return 1
        _print_json(item)
        return 0
    if action == "clear":
        n = engine.store.clear_history()
        print(f"Cleared {n} history entries.")
        return 0
    return 1


def cmd_import_curl(args: argparse.Namespace, engine: ApiStudioEngine) -> int:
    req = import_curl(args.command)
    if args.name:
        req.name = args.name
    out: Dict[str, Any] = {"request": req.to_dict()}
    if args.save_to:
        col = engine.store.get_collection(args.save_to)
        if not col:
            col = engine.store.create_collection(args.save_to)
        out["saved"] = engine.store.save_request(req, col["id"])
    if args.execute:
        out["response"] = engine.send(req, env_id_or_name=args.env).to_dict()
    _print_json(out)
    return 0


def cmd_export_curl(args: argparse.Namespace, engine: ApiStudioEngine) -> int:
    rdict = engine.store.get_request(args.request_id)
    if not rdict:
        print(f"Request not found: {args.request_id}", file=sys.stderr)
        return 1
    req = ApiRequest.from_dict(rdict)
    print(export_curl(req, engine.get_variables(args.env)))
    return 0


def cmd_run_collection(args: argparse.Namespace, engine: ApiStudioEngine) -> int:
    report = engine.run_collection(args.collection, env_id_or_name=args.env)
    if args.json:
        _print_json(report)
    else:
        print(
            f"Collection: {report['collection_name']} ({report['passed_requests']}/{report['total_requests']} passed, "
            f"{report['passed_assertions']}/{report['total_assertions']} assertions, {report['total_elapsed_ms']} ms)"
        )
        for r in report["results"]:
            badge = "PASS" if r["passed"] else "FAIL"
            print(f"  [{badge}] {r['method']} {r['name']} -> {r['status_code']} ({r['elapsed_ms']} ms)")
            if r["error"]:
                print(f"         Error: {r['error']}")
    return 0 if report["all_passed"] else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="curocx-api-studio", description="CurocX API Studio CLI & MCP Server")
    parser.add_argument("--db", default=None, help="Path to SQLite database (defaults to data/api_studio.db)")
    parser.add_argument("--mcp", action="store_true", help="Start JSON-RPC 2.0 stdio MCP Server")

    sub = parser.add_subparsers(dest="cmd")

    # send
    p_send = sub.add_parser("send", help="Execute a real HTTP/REST request")
    p_send.add_argument("url", help="Target URL")
    p_send.add_argument("-X", "--method", default="GET")
    p_send.add_argument("-H", "--header", action="append", help="Header in 'Key: Value' format")
    p_send.add_argument("-P", "--param", action="append", help="Query param in 'key=value' format")
    p_send.add_argument("-d", "--data", default=None, help="Raw body string")
    p_send.add_argument("--raw-type", default="json", choices=["json", "text", "xml", "html", "javascript"])
    p_send.add_argument("--form", action="append", help="Multipart form field 'key=val' or 'key=@file'")
    p_send.add_argument("--bearer", default=None, help="Bearer token")
    p_send.add_argument("--basic", default=None, help="Basic auth 'user:pass'")
    p_send.add_argument("--digest", default=None, help="Digest auth 'user:pass'")
    p_send.add_argument("--api-key", default=None, help="API key 'name:value'")
    p_send.add_argument("--api-key-in", default="header", choices=["header", "query"])
    p_send.add_argument("--env", default=None, help="Environment name or ID")
    p_send.add_argument("--timeout", type=int, default=30000, help="Timeout in ms")
    p_send.add_argument("--no-verify", action="store_true", help="Disable TLS verification")
    p_send.add_argument("--no-redirects", action="store_true", help="Disable redirect following")
    p_send.add_argument("--http1", action="store_true", help="Force HTTP/1.1")
    p_send.add_argument("--assert", dest="assertions", action="append", help="Assertion rule")
    p_send.add_argument("--show-headers", action="store_true")
    p_send.add_argument("--json", action="store_true", help="Output full JSON response object")

    # collections
    p_col = sub.add_parser("collections", help="Manage local collections")
    p_col_sub = p_col.add_subparsers(dest="col_action", required=True)
    p_cl = p_col_sub.add_parser("list")
    p_cl.add_argument("--json", action="store_true")
    p_cc = p_col_sub.add_parser("create")
    p_cc.add_argument("name")
    p_cc.add_argument("--description", default="")
    p_cs = p_col_sub.add_parser("show")
    p_cs.add_argument("target")
    p_cd = p_col_sub.add_parser("delete")
    p_cd.add_argument("target")
    p_ce = p_col_sub.add_parser("export")
    p_ce.add_argument("target")
    p_ce.add_argument("-o", "--output", default=None)
    p_ci = p_col_sub.add_parser("import")
    p_ci.add_argument("file")

    # env
    p_env = sub.add_parser("env", help="Manage local environments")
    p_env_sub = p_env.add_subparsers(dest="env_action", required=True)
    p_el = p_env_sub.add_parser("list")
    p_el.add_argument("--json", action="store_true")
    p_ec = p_env_sub.add_parser("create")
    p_ec.add_argument("name")
    p_ec.add_argument("--activate", action="store_true")
    p_es = p_env_sub.add_parser("set")
    p_es.add_argument("env_name")
    p_es.add_argument("key")
    p_es.add_argument("value")
    p_eu = p_env_sub.add_parser("unset")
    p_eu.add_argument("env_name")
    p_eu.add_argument("key")
    p_ea = p_env_sub.add_parser("activate")
    p_ea.add_argument("env_name")
    p_esh = p_env_sub.add_parser("show")
    p_esh.add_argument("env_name")
    p_ed = p_env_sub.add_parser("delete")
    p_ed.add_argument("env_name")

    # history
    p_his = sub.add_parser("history", help="Inspect request history")
    p_his_sub = p_his.add_subparsers(dest="his_action", required=True)
    p_hl = p_his_sub.add_parser("list")
    p_hl.add_argument("--limit", type=int, default=30)
    p_hl.add_argument("--json", action="store_true")
    p_hs = p_his_sub.add_parser("show")
    p_hs.add_argument("id")
    p_his_sub.add_parser("clear")

    # import-curl
    p_ic = sub.add_parser("import-curl", help="Import a cURL command")
    p_ic.add_argument("command", help="cURL command string")
    p_ic.add_argument("--save-to", default=None, help="Collection ID or name to save into")
    p_ic.add_argument("--name", default=None)
    p_ic.add_argument("--execute", action="store_true")
    p_ic.add_argument("--env", default=None)

    # export-curl
    p_ecurl = sub.add_parser("export-curl", help="Export a saved request as cURL")
    p_ecurl.add_argument("request_id")
    p_ecurl.add_argument("--env", default=None)

    # run-collection
    p_run = sub.add_parser("run-collection", help="Run all requests in a collection sequentially")
    p_run.add_argument("collection", help="Collection ID or name")
    p_run.add_argument("--env", default=None)
    p_run.add_argument("--json", action="store_true")

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.mcp:
        return run_mcp_server(db_path=args.db)

    if not args.cmd:
        parser.print_help()
        return 0

    engine = ApiStudioEngine(db_path=args.db)
    dispatch = {
        "send": cmd_send,
        "collections": cmd_collections,
        "env": cmd_env,
        "history": cmd_history,
        "import-curl": cmd_import_curl,
        "export-curl": cmd_export_curl,
        "run-collection": cmd_run_collection,
    }
    return dispatch[args.cmd](args, engine)


if __name__ == "__main__":
    raise SystemExit(main())
