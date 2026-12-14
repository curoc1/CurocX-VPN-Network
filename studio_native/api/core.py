"""
CurocX API Studio — Core Engine (Headless, Zero Qt)
===================================================
Local-first, zero-login multi-protocol API client engine designed to run
standalone (Desktop UI, CLI, MCP Server) or merge directly into CurocX Core.

Protocols supported over real network sockets:
- HTTP / REST (HTTP/1.1 & HTTP/2 via httpx)
- GraphQL (queries, mutations, variables, real schema introspection)
- WebSocket (live duplex streaming via websockets)
- Socket.IO (real Engine.IO v4 + Socket.IO v4 handshake & events)
- gRPC (real unary HTTP/2 length-prefixed framing + metadata & grpc-status)
- MQTT (real paho-mqtt v3.1.1 / v5 client with TLS, auth, pub/sub)

Storage:
- Local SQLite database (`data/api_studio.db`) for Collections, Environments,
  and Request History. Zero fake/demo data is ever pre-populated.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import datetime as dt
import json
import mimetypes
import os
import random
import re
import shlex
import sqlite3
import ssl
import struct
import threading
import time
import urllib.parse
import uuid
import xml.dom.minidom
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple, Union

import httpx

try:
    import websockets
except ImportError:  # pragma: no cover
    websockets = None  # type: ignore

try:
    import paho.mqtt.client as paho_mqtt
except ImportError:  # pragma: no cover
    paho_mqtt = None  # type: ignore


APP_DIR = Path(__file__).resolve().parent
DEFAULT_DB_PATH = APP_DIR / "data" / "api_studio.db"

HTTP_METHODS = ["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"]
AUTH_TYPES = ["none", "bearer", "basic", "apikey", "digest", "oauth2"]
BODY_MODES = ["none", "form-data", "urlencoded", "raw", "binary", "graphql"]
RAW_CONTENT_TYPES = {
    "json": "application/json",
    "text": "text/plain",
    "xml": "application/xml",
    "html": "text/html",
    "javascript": "application/javascript",
}

GRAPHQL_INTROSPECTION_QUERY = """
query IntrospectionQuery {
  __schema {
    queryType { name }
    mutationType { name }
    subscriptionType { name }
    types {
      kind
      name
      description
      fields(includeDeprecated: true) {
        name
        description
        args {
          name
          description
          type {
            kind
            name
            ofType { kind name ofType { kind name } }
          }
          defaultValue
        }
        type {
          kind
          name
          ofType { kind name ofType { kind name } }
        }
      }
    }
  }
}
""".strip()


def utc_now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def new_id(prefix: str = "") -> str:
    raw = uuid.uuid4().hex[:12]
    return f"{prefix}_{raw}" if prefix else raw


# =============================================================================
# Data Models
# =============================================================================


@dataclass
class AuthConfig:
    type: str = "none"  # none | bearer | basic | apikey | digest | oauth2
    bearer_token: str = ""
    username: str = ""
    password: str = ""
    api_key_name: str = ""
    api_key_value: str = ""
    api_key_in: str = "header"  # header | query
    oauth2_token_url: str = ""
    oauth2_client_id: str = ""
    oauth2_client_secret: str = ""
    oauth2_scope: str = ""
    oauth2_grant_type: str = "client_credentials"
    oauth2_access_token: str = ""
    oauth2_header_prefix: str = "Bearer"

    @classmethod
    def from_dict(cls, data: Optional[Dict[str, Any]]) -> "AuthConfig":
        if not data:
            return cls()
        valid = {f.name for f in cls.__dataclass_fields__.values()}
        return cls(**{k: v for k, v in data.items() if k in valid})


@dataclass
class BodyConfig:
    mode: str = "none"  # none | form-data | urlencoded | raw | binary | graphql
    raw: str = ""
    raw_type: str = "json"  # json | text | xml | html | javascript
    form_data: List[Dict[str, Any]] = field(default_factory=list)
    urlencoded: List[Dict[str, Any]] = field(default_factory=list)
    binary_path: str = ""
    graphql_query: str = ""
    graphql_variables: str = ""

    @classmethod
    def from_dict(cls, data: Optional[Dict[str, Any]]) -> "BodyConfig":
        if not data:
            return cls()
        valid = {f.name for f in cls.__dataclass_fields__.values()}
        return cls(**{k: v for k, v in data.items() if k in valid})


@dataclass
class RequestSettings:
    timeout_ms: int = 30000
    follow_redirects: bool = True
    verify_ssl: bool = True
    http2: bool = True
    max_redirects: int = 10

    @classmethod
    def from_dict(cls, data: Optional[Dict[str, Any]]) -> "RequestSettings":
        if not data:
            return cls()
        valid = {f.name for f in cls.__dataclass_fields__.values()}
        return cls(**{k: v for k, v in data.items() if k in valid})


@dataclass
class ApiRequest:
    id: str = field(default_factory=lambda: new_id("req"))
    name: str = "Untitled Request"
    protocol: str = "http"  # http | websocket | socketio | graphql | grpc | mqtt
    method: str = "GET"
    url: str = ""
    params: List[Dict[str, Any]] = field(default_factory=list)
    headers: List[Dict[str, Any]] = field(default_factory=list)
    cookies: List[Dict[str, Any]] = field(default_factory=list)
    auth: AuthConfig = field(default_factory=AuthConfig)
    body: BodyConfig = field(default_factory=BodyConfig)
    settings: RequestSettings = field(default_factory=RequestSettings)
    pre_request: str = ""
    tests: str = ""
    assertions: List[Dict[str, Any]] = field(default_factory=list)
    collection_id: Optional[str] = None
    extra: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "protocol": self.protocol,
            "method": self.method,
            "url": self.url,
            "params": self.params,
            "headers": self.headers,
            "cookies": self.cookies,
            "auth": asdict(self.auth),
            "body": asdict(self.body),
            "settings": asdict(self.settings),
            "pre_request": self.pre_request,
            "tests": self.tests,
            "assertions": self.assertions,
            "collection_id": self.collection_id,
            "extra": self.extra,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ApiRequest":
        return cls(
            id=data.get("id") or new_id("req"),
            name=data.get("name", "Untitled Request"),
            protocol=data.get("protocol", "http"),
            method=str(data.get("method", "GET")).upper(),
            url=data.get("url", ""),
            params=list(data.get("params") or []),
            headers=list(data.get("headers") or []),
            cookies=list(data.get("cookies") or []),
            auth=AuthConfig.from_dict(data.get("auth")),
            body=BodyConfig.from_dict(data.get("body")),
            settings=RequestSettings.from_dict(data.get("settings")),
            pre_request=data.get("pre_request", ""),
            tests=data.get("tests", ""),
            assertions=list(data.get("assertions") or []),
            collection_id=data.get("collection_id"),
            extra=dict(data.get("extra") or {}),
        )


@dataclass
class ApiResponse:
    ok: bool = False
    status_code: int = 0
    reason: str = ""
    http_version: str = ""
    elapsed_ms: float = 0.0
    size_bytes: int = 0
    headers: Dict[str, str] = field(default_factory=dict)
    headers_list: List[Tuple[str, str]] = field(default_factory=list)
    cookies: List[Dict[str, str]] = field(default_factory=list)
    body_text: str = ""
    body_pretty: str = ""
    content_type: str = ""
    is_binary: bool = False
    body_base64: str = ""
    error: str = ""
    request_url: str = ""
    request_method: str = ""
    assertion_results: List[Dict[str, Any]] = field(default_factory=list)
    timestamp: str = field(default_factory=utc_now_iso)
    grpc_status: Optional[str] = None
    grpc_message: Optional[str] = None
    resolved_vars: Dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


# =============================================================================
# Variable Substitution & Pre-Request / Assertions Engine
# =============================================================================

_VAR_PATTERN = re.compile(r"\{\{\s*([^{}\s]+)\s*\}\}")


def _resolve_dynamic_var(name: str) -> Optional[str]:
    if name == "$timestamp":
        return str(int(time.time()))
    if name == "$isoTimestamp":
        return utc_now_iso()
    if name == "$guid":
        return str(uuid.uuid4())
    if name == "$randomInt":
        return str(random.randint(0, 1000))
    return None


def substitute_vars(text: str, variables: Optional[Dict[str, str]]) -> str:
    if not text or "{{" not in text:
        return text
    env = variables or {}

    def _repl(match: re.Match[str]) -> str:
        key = match.group(1)
        if key in env:
            return str(env[key])
        dyn = _resolve_dynamic_var(key)
        if dyn is not None:
            return dyn
        return match.group(0)

    return _VAR_PATTERN.sub(_repl, text)


def extract_var_names(text: str) -> List[str]:
    if not text:
        return []
    return _VAR_PATTERN.findall(text)


def apply_pre_request(script: str, variables: Dict[str, str]) -> Dict[str, str]:
    """
    Safe declarative pre-request script runner.
    Supports lines like:
      set token = my_value
      set req_id = {{$guid}}
      # comments
    Returns updated copy of variables dict.
    """
    updated = dict(variables)
    if not script or not script.strip():
        return updated
    for raw_line in script.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or line.startswith("//"):
            continue
        m = re.match(r"^(?:set\s+)?([A-Za-z_][A-Za-z0-9_.-]*)\s*=\s*(.+)$", line, flags=re.IGNORECASE)
        if m:
            k = m.group(1).strip()
            v = m.group(2).strip()
            if (v.startswith('"') and v.endswith('"')) or (v.startswith("'") and v.endswith("'")):
                v = v[1:-1]
            updated[k] = substitute_vars(v, updated)
    return updated


def _json_path_get(data: Any, path: str) -> Tuple[bool, Any]:
    """
    Resolve dot/bracket JSON path, e.g. 'data.items[0].name' or '$.user.id'.
    Returns (found, value).
    """
    if path.startswith("$."):
        path = path[2:]
    elif path.startswith("$"):
        path = path[1:]
    if not path:
        return True, data

    tokens: List[Union[str, int]] = []
    for part in path.split("."):
        if not part:
            continue
        # split brackets e.g. items[0][1]
        m = re.match(r"^([^\[\]]*)((?:\[\d+\])+)$", part)
        if m:
            head, brackets = m.group(1), m.group(2)
            if head:
                tokens.append(head)
            for idx in re.findall(r"\[(\d+)\]", brackets):
                tokens.append(int(idx))
        else:
            tokens.append(part)

    cur = data
    for tok in tokens:
        if isinstance(tok, int):
            if isinstance(cur, list) and 0 <= tok < len(cur):
                cur = cur[tok]
            else:
                return False, None
        else:
            if isinstance(cur, dict) and tok in cur:
                cur = cur[tok]
            else:
                return False, None
    return True, cur


def parse_assertion_dsl(text: str) -> List[Dict[str, Any]]:
    """
    Parse human-friendly assertion lines into structured assertion dicts:
      status == 200
      status < 400
      time < 500
      header.content-type contains application/json
      json.user.id == 1
      json.items[0].name exists
      body contains "success"
      body matches ^\\{.*\\}$
    """
    rules: List[Dict[str, Any]] = []
    if not text or not text.strip():
        return rules
    op_map = {
        "==": "eq",
        "!=": "neq",
        "<": "lt",
        "<=": "lte",
        ">": "gt",
        ">=": "gte",
        "contains": "contains",
        "not_contains": "not_contains",
        "matches": "regex",
        "exists": "exists",
    }
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or line.startswith("//"):
            continue
        # Pattern: <lhs> exists
        m_ex = re.match(r"^(\S+)\s+exists$", line, flags=re.IGNORECASE)
        if m_ex:
            lhs = m_ex.group(1)
            target, path = _split_assertion_lhs(lhs)
            rules.append({
                "name": line,
                "target": target,
                "path": path,
                "operator": "exists",
                "expected": "",
                "enabled": True,
            })
            continue

        m = re.match(
            r"^(\S+)\s+(==|!=|<=|>=|<|>|contains|not_contains|matches)\s+(.+)$",
            line,
            flags=re.IGNORECASE,
        )
        if m:
            lhs, raw_op, rhs = m.group(1), m.group(2).lower(), m.group(3).strip()
            if (rhs.startswith('"') and rhs.endswith('"')) or (rhs.startswith("'") and rhs.endswith("'")):
                rhs = rhs[1:-1]
            target, path = _split_assertion_lhs(lhs)
            rules.append({
                "name": line,
                "target": target,
                "path": path,
                "operator": op_map[raw_op],
                "expected": rhs,
                "enabled": True,
            })
    return rules


def _split_assertion_lhs(lhs: str) -> Tuple[str, str]:
    low = lhs.lower()
    if low in ("status", "status_code"):
        return "status", ""
    if low in ("time", "elapsed", "elapsed_ms", "response_time", "response_time_ms"):
        return "response_time_ms", ""
    if low in ("size", "size_bytes"):
        return "size_bytes", ""
    if low == "body":
        return "body", ""
    if low.startswith("header."):
        return "header", lhs[7:]
    if low.startswith("headers."):
        return "header", lhs[8:]
    if low.startswith("json."):
        return "json_path", lhs[5:]
    if low.startswith("$."):
        return "json_path", lhs[2:]
    return "body", lhs


def _compare_values(actual: Any, operator: str, expected: str, exists_flag: bool = True) -> bool:
    if operator == "exists":
        return exists_flag and actual is not None
    if not exists_flag:
        return False

    if operator in ("lt", "lte", "gt", "gte"):
        try:
            a_num = float(actual)
            e_num = float(expected)
        except (ValueError, TypeError):
            return False
        if operator == "lt":
            return a_num < e_num
        if operator == "lte":
            return a_num <= e_num
        if operator == "gt":
            return a_num > e_num
        if operator == "gte":
            return a_num >= e_num

    if operator == "eq":
        if isinstance(actual, bool):
            return str(actual).lower() == expected.lower()
        if isinstance(actual, (int, float)):
            try:
                return float(actual) == float(expected)
            except ValueError:
                pass
        return str(actual) == str(expected)

    if operator == "neq":
        return not _compare_values(actual, "eq", expected, exists_flag)

    if operator == "contains":
        return str(expected).lower() in str(actual).lower()

    if operator == "not_contains":
        return str(expected).lower() not in str(actual).lower()

    if operator == "regex":
        try:
            return re.search(expected, str(actual)) is not None
        except re.error:
            return False

    return False


def evaluate_assertions(
    response: ApiResponse,
    structured_assertions: Optional[List[Dict[str, Any]]] = None,
    dsl_text: str = "",
    variables: Optional[Dict[str, str]] = None,
) -> List[Dict[str, Any]]:
    rules: List[Dict[str, Any]] = []
    if structured_assertions:
        rules.extend(structured_assertions)
    if dsl_text:
        rules.extend(parse_assertion_dsl(dsl_text))

    parsed_json: Any = None
    json_loaded = False

    def _get_json() -> Tuple[bool, Any]:
        nonlocal parsed_json, json_loaded
        if not json_loaded:
            json_loaded = True
            try:
                parsed_json = json.loads(response.body_text)
            except Exception:
                parsed_json = None
        return parsed_json is not None, parsed_json

    headers_lower = {k.lower(): v for k, v in response.headers.items()}
    results: List[Dict[str, Any]] = []

    for rule in rules:
        if not rule.get("enabled", True):
            continue
        target = str(rule.get("target", "status"))
        operator = str(rule.get("operator", "eq"))
        path = substitute_vars(str(rule.get("path", "")), variables)
        expected = substitute_vars(str(rule.get("expected", "")), variables)
        name = rule.get("name") or f"{target}{('.' + path) if path else ''} {operator} {expected}".strip()

        exists_flag = True
        actual: Any = None

        if target == "status":
            actual = response.status_code
        elif target == "response_time_ms":
            actual = round(response.elapsed_ms, 2)
        elif target == "size_bytes":
            actual = response.size_bytes
        elif target == "header":
            key_l = path.lower()
            if key_l in headers_lower:
                actual = headers_lower[key_l]
            else:
                exists_flag = False
                actual = None
        elif target in ("body", "body_contains", "body_equals"):
            actual = response.body_text
            if target == "body_contains" and operator == "eq":
                operator = "contains"
        elif target == "json_path":
            ok_j, jdata = _get_json()
            if ok_j:
                exists_flag, actual = _json_path_get(jdata, path)
            else:
                exists_flag = False
                actual = None
        else:
            exists_flag = False

        passed = _compare_values(actual, operator, expected, exists_flag)
        msg = "PASS" if passed else f"Expected {operator} '{expected}', got '{actual}'"
        results.append({
            "name": name,
            "passed": passed,
            "actual": actual if not isinstance(actual, (dict, list)) else json.dumps(actual),
            "expected": expected,
            "operator": operator,
            "message": msg,
        })

    return results


# =============================================================================
# Pretty Formatting Helpers
# =============================================================================


def format_body_pretty(body_text: str, content_type: str = "") -> str:
    ct = (content_type or "").lower()
    stripped = body_text.strip()
    if "json" in ct or (stripped.startswith("{") and stripped.endswith("}")) or (
        stripped.startswith("[") and stripped.endswith("]")
    ):
        try:
            return json.dumps(json.loads(body_text), indent=2, ensure_ascii=False)
        except Exception:
            pass
    if "xml" in ct or (stripped.startswith("<") and stripped.endswith(">") and "<!doctype html" not in stripped[:40].lower()):
        try:
            dom = xml.dom.minidom.parseString(body_text.encode("utf-8"))
            return dom.toprettyxml(indent="  ")
        except Exception:
            pass
    return body_text


def format_size(size_bytes: int) -> str:
    if size_bytes < 1024:
        return f"{size_bytes} B"
    if size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.2f} KB"
    return f"{size_bytes / (1024 * 1024):.2f} MB"


# =============================================================================
# SQLite Local Persistence Store
# =============================================================================


class ApiStudioStore:
    """Thread-safe local SQLite storage for Collections, Environments, and History."""

    def __init__(self, db_path: Union[str, Path, None] = None) -> None:
        self.db_path = Path(db_path) if db_path else DEFAULT_DB_PATH
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._init_schema()

    @contextlib.contextmanager
    def _connect(self):
        conn = sqlite3.connect(str(self.db_path), timeout=15.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS collections (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    description TEXT DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS requests (
                    id TEXT PRIMARY KEY,
                    collection_id TEXT NOT NULL,
                    name TEXT NOT NULL,
                    protocol TEXT NOT NULL DEFAULT 'http',
                    method TEXT NOT NULL DEFAULT 'GET',
                    url TEXT NOT NULL DEFAULT '',
                    payload_json TEXT NOT NULL,
                    sort_order INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (collection_id) REFERENCES collections(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS environments (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL UNIQUE,
                    variables_json TEXT NOT NULL DEFAULT '{}',
                    is_active INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS history (
                    id TEXT PRIMARY KEY,
                    timestamp TEXT NOT NULL,
                    protocol TEXT NOT NULL DEFAULT 'http',
                    method TEXT NOT NULL DEFAULT 'GET',
                    url TEXT NOT NULL DEFAULT '',
                    status_code INTEGER NOT NULL DEFAULT 0,
                    elapsed_ms REAL NOT NULL DEFAULT 0,
                    size_bytes INTEGER NOT NULL DEFAULT 0,
                    request_json TEXT NOT NULL,
                    response_summary_json TEXT NOT NULL
                );
                """
            )

    # --- Collections ---

    def create_collection(self, name: str, description: str = "", collection_id: Optional[str] = None) -> Dict[str, Any]:
        cid = collection_id or new_id("col")
        now = utc_now_iso()
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO collections (id, name, description, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
                (cid, name.strip() or "Untitled Collection", description, now, now),
            )
        return self.get_collection(cid)  # type: ignore

    def rename_collection(self, collection_id: str, new_name: str) -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "UPDATE collections SET name = ?, updated_at = ? WHERE id = ?",
                (new_name.strip(), utc_now_iso(), collection_id),
            )
            return cur.rowcount > 0

    def delete_collection(self, collection_id: str) -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM collections WHERE id = ?", (collection_id,))
            return cur.rowcount > 0

    def get_collection(self, collection_id_or_name: str) -> Optional[Dict[str, Any]]:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM collections WHERE id = ? OR lower(name) = lower(?) LIMIT 1",
                (collection_id_or_name, collection_id_or_name),
            ).fetchone()
            if not row:
                return None
            col = dict(row)
            reqs = conn.execute(
                "SELECT * FROM requests WHERE collection_id = ? ORDER BY sort_order ASC, created_at ASC",
                (col["id"],),
            ).fetchall()
            col["requests"] = [self._row_to_request(r) for r in reqs]
            return col

    def list_collections(self) -> List[Dict[str, Any]]:
        with self._lock, self._connect() as conn:
            cols = conn.execute("SELECT * FROM collections ORDER BY created_at ASC").fetchall()
            out: List[Dict[str, Any]] = []
            for row in cols:
                c = dict(row)
                reqs = conn.execute(
                    "SELECT * FROM requests WHERE collection_id = ? ORDER BY sort_order ASC, created_at ASC",
                    (c["id"],),
                ).fetchall()
                c["requests"] = [self._row_to_request(r) for r in reqs]
                out.append(c)
            return out

    # --- Saved Requests ---

    @staticmethod
    def _row_to_request(row: sqlite3.Row) -> Dict[str, Any]:
        payload = json.loads(row["payload_json"])
        payload["id"] = row["id"]
        payload["collection_id"] = row["collection_id"]
        payload["name"] = row["name"]
        payload["protocol"] = row["protocol"]
        payload["method"] = row["method"]
        payload["url"] = row["url"]
        return payload

    def save_request(self, req: Union[ApiRequest, Dict[str, Any]], collection_id: str) -> Dict[str, Any]:
        req_obj = req if isinstance(req, ApiRequest) else ApiRequest.from_dict(req)
        req_obj.collection_id = collection_id
        now = utc_now_iso()
        payload_str = json.dumps(req_obj.to_dict(), ensure_ascii=False)
        with self._lock, self._connect() as conn:
            existing = conn.execute("SELECT id FROM requests WHERE id = ?", (req_obj.id,)).fetchone()
            if existing:
                conn.execute(
                    """
                    UPDATE requests
                    SET collection_id = ?, name = ?, protocol = ?, method = ?, url = ?, payload_json = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        collection_id,
                        req_obj.name,
                        req_obj.protocol,
                        req_obj.method,
                        req_obj.url,
                        payload_str,
                        now,
                        req_obj.id,
                    ),
                )
            else:
                cnt = conn.execute(
                    "SELECT COALESCE(MAX(sort_order), -1) + 1 FROM requests WHERE collection_id = ?",
                    (collection_id,),
                ).fetchone()[0]
                conn.execute(
                    """
                    INSERT INTO requests
                        (id, collection_id, name, protocol, method, url, payload_json, sort_order, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        req_obj.id,
                        collection_id,
                        req_obj.name,
                        req_obj.protocol,
                        req_obj.method,
                        req_obj.url,
                        payload_str,
                        cnt,
                        now,
                        now,
                    ),
                )
            conn.execute("UPDATE collections SET updated_at = ? WHERE id = ?", (now, collection_id))
        return req_obj.to_dict()

    def get_request(self, request_id: str) -> Optional[Dict[str, Any]]:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM requests WHERE id = ?", (request_id,)).fetchone()
            return self._row_to_request(row) if row else None

    def delete_request(self, request_id: str) -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM requests WHERE id = ?", (request_id,))
            return cur.rowcount > 0

    # --- Environments ---

    def create_environment(
        self, name: str, variables: Optional[Dict[str, str]] = None, activate: bool = False
    ) -> Dict[str, Any]:
        eid = new_id("env")
        now = utc_now_iso()
        vars_dict = {str(k): str(v) for k, v in (variables or {}).items()}
        with self._lock, self._connect() as conn:
            if activate:
                conn.execute("UPDATE environments SET is_active = 0")
            conn.execute(
                """
                INSERT INTO environments (id, name, variables_json, is_active, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (eid, name.strip(), json.dumps(vars_dict, ensure_ascii=False), 1 if activate else 0, now, now),
            )
        return self.get_environment(eid)  # type: ignore

    def list_environments(self) -> List[Dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT * FROM environments ORDER BY created_at ASC").fetchall()
            out: List[Dict[str, Any]] = []
            for r in rows:
                d = dict(r)
                d["variables"] = json.loads(d.pop("variables_json") or "{}")
                d["is_active"] = bool(d["is_active"])
                out.append(d)
            return out

    def get_environment(self, env_id_or_name: str) -> Optional[Dict[str, Any]]:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM environments WHERE id = ? OR lower(name) = lower(?) LIMIT 1",
                (env_id_or_name, env_id_or_name),
            ).fetchone()
            if not row:
                return None
            d = dict(row)
            d["variables"] = json.loads(d.pop("variables_json") or "{}")
            d["is_active"] = bool(d["is_active"])
            return d

    def get_active_environment(self) -> Optional[Dict[str, Any]]:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM environments WHERE is_active = 1 LIMIT 1").fetchone()
            if not row:
                return None
            d = dict(row)
            d["variables"] = json.loads(d.pop("variables_json") or "{}")
            d["is_active"] = True
            return d

    def set_active_environment(self, env_id_or_name: Optional[str]) -> bool:
        with self._lock, self._connect() as conn:
            conn.execute("UPDATE environments SET is_active = 0")
            if not env_id_or_name:
                return True
            cur = conn.execute(
                "UPDATE environments SET is_active = 1, updated_at = ? WHERE id = ? OR lower(name) = lower(?)",
                (utc_now_iso(), env_id_or_name, env_id_or_name),
            )
            return cur.rowcount > 0

    def update_environment_variables(self, env_id_or_name: str, variables: Dict[str, str]) -> Optional[Dict[str, Any]]:
        env = self.get_environment(env_id_or_name)
        if not env:
            return None
        clean = {str(k): str(v) for k, v in variables.items() if str(k).strip()}
        with self._lock, self._connect() as conn:
            conn.execute(
                "UPDATE environments SET variables_json = ?, updated_at = ? WHERE id = ?",
                (json.dumps(clean, ensure_ascii=False), utc_now_iso(), env["id"]),
            )
        return self.get_environment(env["id"])

    def set_environment_variable(self, env_id_or_name: str, key: str, value: str) -> Dict[str, Any]:
        env = self.get_environment(env_id_or_name)
        if not env:
            env = self.create_environment(env_id_or_name, {key: value})
            return env
        vars_map = dict(env["variables"])
        vars_map[str(key)] = str(value)
        return self.update_environment_variables(env["id"], vars_map)  # type: ignore

    def unset_environment_variable(self, env_id_or_name: str, key: str) -> Optional[Dict[str, Any]]:
        env = self.get_environment(env_id_or_name)
        if not env:
            return None
        vars_map = dict(env["variables"])
        vars_map.pop(key, None)
        return self.update_environment_variables(env["id"], vars_map)

    def delete_environment(self, env_id_or_name: str) -> bool:
        env = self.get_environment(env_id_or_name)
        if not env:
            return False
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM environments WHERE id = ?", (env["id"],))
            return cur.rowcount > 0

    # --- History ---

    def record_history(self, req: ApiRequest, resp: ApiResponse) -> str:
        hid = new_id("his")
        summary = {
            "ok": resp.ok,
            "status_code": resp.status_code,
            "reason": resp.reason,
            "http_version": resp.http_version,
            "elapsed_ms": resp.elapsed_ms,
            "size_bytes": resp.size_bytes,
            "content_type": resp.content_type,
            "error": resp.error,
            "headers": resp.headers,
            "body_preview": resp.body_text[:4000],
            "assertion_results": resp.assertion_results,
            "grpc_status": resp.grpc_status,
            "grpc_message": resp.grpc_message,
        }
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO history
                    (id, timestamp, protocol, method, url, status_code, elapsed_ms, size_bytes, request_json, response_summary_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    hid,
                    resp.timestamp,
                    req.protocol,
                    req.method,
                    resp.request_url or req.url,
                    resp.status_code,
                    round(resp.elapsed_ms, 2),
                    resp.size_bytes,
                    json.dumps(req.to_dict(), ensure_ascii=False),
                    json.dumps(summary, ensure_ascii=False),
                ),
            )
        return hid

    def list_history(self, limit: int = 100) -> List[Dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM history ORDER BY timestamp DESC LIMIT ?", (int(limit),)
            ).fetchall()
            out: List[Dict[str, Any]] = []
            for r in rows:
                d = dict(r)
                d["request"] = json.loads(d.pop("request_json"))
                d["response_summary"] = json.loads(d.pop("response_summary_json"))
                out.append(d)
            return out

    def get_history_item(self, history_id: str) -> Optional[Dict[str, Any]]:
        with self._lock, self._connect() as conn:
            r = conn.execute("SELECT * FROM history WHERE id = ?", (history_id,)).fetchone()
            if not r:
                return None
            d = dict(r)
            d["request"] = json.loads(d.pop("request_json"))
            d["response_summary"] = json.loads(d.pop("response_summary_json"))
            return d

    def delete_history_item(self, history_id: str) -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM history WHERE id = ?", (history_id,))
            return cur.rowcount > 0

    def clear_history(self) -> int:
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM history")
            return cur.rowcount


# =============================================================================
# HTTP / REST / OAuth2 / GraphQL / gRPC Execution
# =============================================================================


def _build_url_with_params(base_url: str, params: List[Tuple[str, str]]) -> str:
    if not params:
        return base_url
    parsed = urllib.parse.urlsplit(base_url)
    existing = urllib.parse.parse_qsl(parsed.query, keep_blank_values=True)
    combined = existing + params
    new_query = urllib.parse.urlencode(combined, doseq=True)
    return urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, parsed.path, new_query, parsed.fragment))


def _ensure_url_scheme(url: str, default_scheme: str = "http") -> str:
    u = url.strip()
    if not u:
        return u
    if "://" not in u:
        return f"{default_scheme}://{u}"
    return u


def fetch_oauth2_token(
    token_url: str,
    client_id: str,
    client_secret: str,
    grant_type: str = "client_credentials",
    scope: str = "",
    username: str = "",
    password: str = "",
    verify_ssl: bool = True,
    timeout_s: float = 15.0,
) -> Dict[str, Any]:
    """Perform a real OAuth 2.0 token request against a token endpoint."""
    url = _ensure_url_scheme(token_url, "https")
    data: Dict[str, str] = {"grant_type": grant_type}
    if client_id:
        data["client_id"] = client_id
    if client_secret:
        data["client_secret"] = client_secret
    if scope:
        data["scope"] = scope
    if grant_type == "password":
        data["username"] = username
        data["password"] = password

    with httpx.Client(verify=verify_ssl, timeout=timeout_s, follow_redirects=True) as client:
        resp = client.post(url, data=data, headers={"Accept": "application/json"})
        try:
            body = resp.json()
        except Exception:
            body = {"raw": resp.text}
        return {
            "ok": 200 <= resp.status_code < 300,
            "status_code": resp.status_code,
            "access_token": body.get("access_token", "") if isinstance(body, dict) else "",
            "token_type": body.get("token_type", "Bearer") if isinstance(body, dict) else "Bearer",
            "expires_in": body.get("expires_in") if isinstance(body, dict) else None,
            "response": body,
        }


def execute_http(
    request: ApiRequest,
    variables: Optional[Dict[str, str]] = None,
    store: Optional[ApiStudioStore] = None,
    save_history: bool = True,
) -> ApiResponse:
    """Execute a real HTTP/REST or GraphQL request over network sockets via httpx."""
    env_vars = apply_pre_request(request.pre_request, dict(variables or {}))

    raw_url = substitute_vars(request.url.strip(), env_vars)
    if not raw_url:
        return ApiResponse(ok=False, error="Request URL is empty.", resolved_vars=env_vars)

    url = _ensure_url_scheme(raw_url, "http")
    method = (request.method or "GET").upper()
    if request.protocol == "graphql":
        method = "POST"

    # Query params
    query_pairs: List[Tuple[str, str]] = []
    for p in request.params:
        if p.get("enabled", True) and str(p.get("key", "")).strip():
            query_pairs.append(
                (substitute_vars(str(p["key"]), env_vars), substitute_vars(str(p.get("value", "")), env_vars))
            )

    # Headers (preserve case but track lowercased keys)
    headers: Dict[str, str] = {}
    headers_lower: Dict[str, str] = {}
    for h in request.headers:
        if h.get("enabled", True) and str(h.get("key", "")).strip():
            hk = substitute_vars(str(h["key"]).strip(), env_vars)
            hv = substitute_vars(str(h.get("value", "")), env_vars)
            headers[hk] = hv
            headers_lower[hk.lower()] = hk

    # Cookies
    cookies_dict: Dict[str, str] = {}
    for c in request.cookies:
        if c.get("enabled", True) and str(c.get("key", "")).strip():
            ck = substitute_vars(str(c["key"]).strip(), env_vars)
            cv = substitute_vars(str(c.get("value", "")), env_vars)
            cookies_dict[ck] = cv

    # Auth
    httpx_auth: Any = None
    auth_cfg = request.auth
    auth_type = (auth_cfg.type or "none").lower()
    if auth_type == "bearer":
        tok = substitute_vars(auth_cfg.bearer_token, env_vars)
        if tok and "authorization" not in headers_lower:
            headers["Authorization"] = f"Bearer {tok}"
            headers_lower["authorization"] = "Authorization"
    elif auth_type == "basic":
        u = substitute_vars(auth_cfg.username, env_vars)
        p = substitute_vars(auth_cfg.password, env_vars)
        httpx_auth = httpx.BasicAuth(u, p)
    elif auth_type == "digest":
        u = substitute_vars(auth_cfg.username, env_vars)
        p = substitute_vars(auth_cfg.password, env_vars)
        httpx_auth = httpx.DigestAuth(u, p)
    elif auth_type == "apikey":
        ak_name = substitute_vars(auth_cfg.api_key_name, env_vars)
        ak_val = substitute_vars(auth_cfg.api_key_value, env_vars)
        if ak_name:
            if auth_cfg.api_key_in == "query":
                query_pairs.append((ak_name, ak_val))
            else:
                headers[ak_name] = ak_val
                headers_lower[ak_name.lower()] = ak_name
    elif auth_type == "oauth2":
        tok = substitute_vars(auth_cfg.oauth2_access_token, env_vars)
        prefix = substitute_vars(auth_cfg.oauth2_header_prefix or "Bearer", env_vars)
        if tok and "authorization" not in headers_lower:
            headers["Authorization"] = f"{prefix} {tok}".strip()
            headers_lower["authorization"] = "Authorization"

    final_url = _build_url_with_params(url, query_pairs)

    # Body preparation
    content_bytes: Optional[bytes] = None
    data_payload: Any = None
    files_payload: Any = None
    open_file_handles: List[Any] = []

    body_cfg = request.body
    mode = "graphql" if request.protocol == "graphql" else (body_cfg.mode or "none").lower()

    try:
        if mode == "raw":
            raw_text = substitute_vars(body_cfg.raw or "", env_vars)
            content_bytes = raw_text.encode("utf-8")
            if "content-type" not in headers_lower:
                headers["Content-Type"] = RAW_CONTENT_TYPES.get(body_cfg.raw_type, "text/plain")
        elif mode == "urlencoded":
            pairs: List[Tuple[str, str]] = []
            for row in body_cfg.urlencoded:
                if row.get("enabled", True) and str(row.get("key", "")).strip():
                    pairs.append(
                        (substitute_vars(str(row["key"]), env_vars), substitute_vars(str(row.get("value", "")), env_vars))
                    )
            content_bytes = urllib.parse.urlencode(pairs, doseq=True).encode("utf-8")
            if "content-type" not in headers_lower:
                headers["Content-Type"] = "application/x-www-form-urlencoded"
        elif mode == "form-data":
            mp_fields: List[Tuple[str, Any]] = []
            for row in body_cfg.form_data:
                if not row.get("enabled", True) or not str(row.get("key", "")).strip():
                    continue
                fk = substitute_vars(str(row["key"]), env_vars)
                fv = substitute_vars(str(row.get("value", "")), env_vars)
                if row.get("type") == "file" and fv:
                    fpath = Path(fv)
                    if not fpath.is_file():
                        raise FileNotFoundError(f"Multipart upload file not found: {fv}")
                    fh = open(fpath, "rb")
                    open_file_handles.append(fh)
                    mime = mimetypes.guess_type(str(fpath))[0] or "application/octet-stream"
                    mp_fields.append((fk, (fpath.name, fh, mime)))
                else:
                    mp_fields.append((fk, (None, fv)))
            files_payload = mp_fields if mp_fields else None
        elif mode == "binary":
            bpath = substitute_vars(body_cfg.binary_path or "", env_vars)
            if bpath:
                fp = Path(bpath)
                if not fp.is_file():
                    raise FileNotFoundError(f"Binary body file not found: {bpath}")
                content_bytes = fp.read_bytes()
                if "content-type" not in headers_lower:
                    headers["Content-Type"] = mimetypes.guess_type(str(fp))[0] or "application/octet-stream"
        elif mode == "graphql":
            gql_query = substitute_vars(body_cfg.graphql_query or "", env_vars)
            gql_vars_raw = substitute_vars(body_cfg.graphql_variables or "", env_vars).strip()
            gql_vars: Any = {}
            if gql_vars_raw:
                gql_vars = json.loads(gql_vars_raw)
            gql_payload = {"query": gql_query, "variables": gql_vars}
            content_bytes = json.dumps(gql_payload, ensure_ascii=False).encode("utf-8")
            if "content-type" not in headers_lower:
                headers["Content-Type"] = "application/json"

        timeout_s = max(0.5, (request.settings.timeout_ms or 30000) / 1000.0)
        start = time.perf_counter()

        with httpx.Client(
            http2=bool(request.settings.http2),
            verify=bool(request.settings.verify_ssl),
            follow_redirects=bool(request.settings.follow_redirects),
            max_redirects=int(request.settings.max_redirects or 10),
            timeout=timeout_s,
            cookies=cookies_dict or None,
        ) as client:
            resp = client.request(
                method=method,
                url=final_url,
                headers=headers,
                auth=httpx_auth,
                content=content_bytes,
                data=data_payload,
                files=files_payload,
            )

        elapsed_ms = (time.perf_counter() - start) * 1000.0
        raw_bytes = resp.content
        ct = resp.headers.get("content-type", "")
        is_binary = any(
            ct.lower().startswith(p)
            for p in ("image/", "audio/", "video/", "application/octet-stream", "application/pdf", "application/zip")
        )

        if is_binary:
            body_text = f"<binary payload: {len(raw_bytes)} bytes ({ct})>"
            body_pretty = body_text
            body_b64 = base64.b64encode(raw_bytes).decode("ascii")
        else:
            body_text = resp.text
            body_pretty = format_body_pretty(body_text, ct)
            body_b64 = ""

        resp_headers_list = list(resp.headers.multi_items())
        resp_headers_dict = dict(resp.headers)
        resp_cookies: List[Dict[str, str]] = []
        for ck in resp.cookies.jar:
            resp_cookies.append({
                "name": ck.name,
                "value": ck.value or "",
                "domain": ck.domain or "",
                "path": ck.path or "/",
            })

        api_resp = ApiResponse(
            ok=200 <= resp.status_code < 400,
            status_code=resp.status_code,
            reason=resp.reason_phrase or "",
            http_version=resp.http_version or "HTTP/1.1",
            elapsed_ms=round(elapsed_ms, 2),
            size_bytes=len(raw_bytes),
            headers=resp_headers_dict,
            headers_list=resp_headers_list,
            cookies=resp_cookies,
            body_text=body_text,
            body_pretty=body_pretty,
            content_type=ct,
            is_binary=is_binary,
            body_base64=body_b64,
            request_url=str(resp.request.url),
            request_method=method,
            resolved_vars=env_vars,
        )
        api_resp.assertion_results = evaluate_assertions(
            api_resp, request.assertions, request.tests, env_vars
        )
    except Exception as exc:
        api_resp = ApiResponse(
            ok=False,
            status_code=0,
            error=f"{type(exc).__name__}: {exc}",
            request_url=final_url,
            request_method=method,
            resolved_vars=env_vars,
        )
    finally:
        for fh in open_file_handles:
            try:
                fh.close()
            except Exception:
                pass

    if store is not None and save_history:
        try:
            store.record_history(request, api_resp)
        except Exception:
            pass

    return api_resp


def introspect_graphql(
    url: str,
    headers: Optional[List[Dict[str, Any]]] = None,
    auth: Optional[AuthConfig] = None,
    settings: Optional[RequestSettings] = None,
    variables: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """Execute a real GraphQL IntrospectionQuery against a GraphQL endpoint."""
    req = ApiRequest(
        name="GraphQL Introspection",
        protocol="graphql",
        method="POST",
        url=url,
        headers=headers or [],
        auth=auth or AuthConfig(),
        body=BodyConfig(mode="graphql", graphql_query=GRAPHQL_INTROSPECTION_QUERY, graphql_variables="{}"),
        settings=settings or RequestSettings(),
    )
    resp = execute_http(req, variables=variables, store=None, save_history=False)
    if not resp.ok:
        return {"ok": False, "error": resp.error or f"HTTP {resp.status_code}", "response": resp.to_dict()}

    try:
        payload = json.loads(resp.body_text)
        schema = (payload.get("data") or {}).get("__schema")
        if not schema:
            return {"ok": False, "error": "No __schema in GraphQL response", "raw": payload}
        q_name = (schema.get("queryType") or {}).get("name")
        m_name = (schema.get("mutationType") or {}).get("name")
        s_name = (schema.get("subscriptionType") or {}).get("name")
        types_by_name = {t["name"]: t for t in (schema.get("types") or []) if t.get("name")}
        return {
            "ok": True,
            "query_type": q_name,
            "mutation_type": m_name,
            "subscription_type": s_name,
            "queries": (types_by_name.get(q_name, {}).get("fields") or []) if q_name else [],
            "mutations": (types_by_name.get(m_name, {}).get("fields") or []) if m_name else [],
            "subscriptions": (types_by_name.get(s_name, {}).get("fields") or []) if s_name else [],
            "types_count": len(types_by_name),
            "elapsed_ms": resp.elapsed_ms,
        }
    except Exception as exc:
        return {"ok": False, "error": f"Failed to parse introspection JSON: {exc}"}


def execute_grpc(
    url: str,
    service_method: str,
    payload: str = "",
    payload_format: str = "utf8",  # utf8 | hex
    metadata: Optional[List[Dict[str, Any]]] = None,
    auth: Optional[AuthConfig] = None,
    settings: Optional[RequestSettings] = None,
    variables: Optional[Dict[str, str]] = None,
    store: Optional[ApiStudioStore] = None,
    save_history: bool = True,
) -> ApiResponse:
    """
    Real gRPC-over-HTTP/2 unary request sender.
    Frames payload with 5-byte gRPC Length-Prefixed-Message header:
      [compressed_flag (1 byte = 0)] [message_length (4 bytes big-endian)] [message_bytes]
    """
    env_vars = dict(variables or {})
    base_url = _ensure_url_scheme(substitute_vars(url.strip(), env_vars), "https").rstrip("/")
    sm = substitute_vars(service_method.strip(), env_vars)
    if sm and not sm.startswith("/"):
        sm = "/" + sm
    full_url = f"{base_url}{sm}"

    cfg = settings or RequestSettings(http2=True)
    hdrs: Dict[str, str] = {
        "content-type": "application/grpc",
        "te": "trailers",
        "user-agent": "curocx-api-studio-grpc/1.0",
    }
    for row in metadata or []:
        if row.get("enabled", True) and str(row.get("key", "")).strip():
            k = substitute_vars(str(row["key"]).strip(), env_vars).lower()
            v = substitute_vars(str(row.get("value", "")), env_vars)
            hdrs[k] = v

    if auth and auth.type == "bearer" and auth.bearer_token:
        hdrs["authorization"] = f"Bearer {substitute_vars(auth.bearer_token, env_vars)}"
    elif auth and auth.type == "apikey" and auth.api_key_name:
        hdrs[substitute_vars(auth.api_key_name, env_vars).lower()] = substitute_vars(auth.api_key_value, env_vars)

    resolved_payload = substitute_vars(payload or "", env_vars)
    try:
        if payload_format == "hex":
            cleaned = re.sub(r"\s+", "", resolved_payload)
            msg_bytes = bytes.fromhex(cleaned) if cleaned else b""
        else:
            msg_bytes = resolved_payload.encode("utf-8")

        framed = struct.pack(">BI", 0, len(msg_bytes)) + msg_bytes
        timeout_s = max(0.5, (cfg.timeout_ms or 30000) / 1000.0)
        start = time.perf_counter()

        # Use HTTP/2 transport (handles both TLS ALPN h2 and h2c)
        with httpx.Client(http2=True, verify=bool(cfg.verify_ssl), timeout=timeout_s) as client:
            resp = client.post(full_url, content=framed, headers=hdrs)

        elapsed_ms = (time.perf_counter() - start) * 1000.0
        raw = resp.content
        grpc_status = resp.headers.get("grpc-status", "0" if resp.status_code == 200 else str(resp.status_code))
        grpc_message = urllib.parse.unquote(resp.headers.get("grpc-message", ""))

        decoded_frames: List[str] = []
        offset = 0
        while offset + 5 <= len(raw):
            _flag, length = struct.unpack(">BI", raw[offset : offset + 5])
            offset += 5
            chunk = raw[offset : offset + length]
            offset += length
            try:
                decoded_frames.append(format_body_pretty(chunk.decode("utf-8"), "application/json"))
            except UnicodeDecodeError:
                decoded_frames.append(f"<protobuf/binary {len(chunk)}B hex>\n{chunk.hex(' ')}")

        if decoded_frames:
            body_text = "\n---\n".join(decoded_frames)
        elif raw:
            try:
                body_text = raw.decode("utf-8")
            except UnicodeDecodeError:
                body_text = raw.hex(" ")
        else:
            body_text = ""

        api_resp = ApiResponse(
            ok=(resp.status_code == 200 and grpc_status in ("0", "")),
            status_code=resp.status_code,
            reason=resp.reason_phrase or "",
            http_version=resp.http_version or "HTTP/2",
            elapsed_ms=round(elapsed_ms, 2),
            size_bytes=len(raw),
            headers=dict(resp.headers),
            headers_list=list(resp.headers.multi_items()),
            body_text=body_text,
            body_pretty=format_body_pretty(body_text, resp.headers.get("content-type", "")),
            content_type=resp.headers.get("content-type", "application/grpc"),
            request_url=full_url,
            request_method="gRPC",
            grpc_status=grpc_status,
            grpc_message=grpc_message,
            resolved_vars=env_vars,
        )
    except Exception as exc:
        api_resp = ApiResponse(
            ok=False,
            status_code=0,
            error=f"{type(exc).__name__}: {exc}",
            request_url=full_url,
            request_method="gRPC",
            grpc_status="14",
            grpc_message=str(exc),
            resolved_vars=env_vars,
        )

    if store is not None and save_history:
        req_rec = ApiRequest(
            name=f"gRPC {sm or base_url}",
            protocol="grpc",
            method="gRPC",
            url=full_url,
            body=BodyConfig(mode="raw", raw=payload, raw_type="json"),
            extra={"service_method": sm, "payload_format": payload_format},
        )
        try:
            store.record_history(req_rec, api_resp)
        except Exception:
            pass

    return api_resp


# =============================================================================
# Real WebSocket Client Session
# =============================================================================


class WebSocketSession:
    """Real live WebSocket client backed by `websockets` on a background asyncio thread."""

    def __init__(
        self,
        on_status: Optional[Callable[[str, str], None]] = None,
        on_message: Optional[Callable[[str, str, str], None]] = None,
        on_error: Optional[Callable[[str], None]] = None,
    ) -> None:
        self.on_status = on_status
        self.on_message = on_message  # (direction: sent|recv|sys, payload, timestamp)
        self.on_error = on_error
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._thread: Optional[threading.Thread] = None
        self._ws: Any = None
        self._stop_event: Optional[asyncio.Event] = None
        self.connected = False

    def _emit_status(self, state: str, detail: str = "") -> None:
        if self.on_status:
            self.on_status(state, detail)

    def _emit_msg(self, direction: str, payload: str) -> None:
        if self.on_message:
            self.on_message(direction, payload, utc_now_iso())

    def connect(
        self,
        url: str,
        headers: Optional[Dict[str, str]] = None,
        params: Optional[List[Tuple[str, str]]] = None,
        verify_ssl: bool = True,
    ) -> None:
        if websockets is None:
            if self.on_error:
                self.on_error("websockets library is not installed.")
            return
        self.disconnect()
        full_url = _build_url_with_params(_ensure_url_scheme(url.strip(), "ws"), params or [])

        def _runner() -> None:
            self._loop = asyncio.new_event_loop()
            asyncio.set_event_loop(self._loop)
            self._stop_event = asyncio.Event()
            try:
                self._loop.run_until_complete(self._run(full_url, headers or {}, verify_ssl))
            finally:
                try:
                    self._loop.close()
                except Exception:
                    pass
                self._loop = None

        self._thread = threading.Thread(target=_runner, daemon=True, name="CurocX-WS")
        self._thread.start()

    async def _run(self, url: str, headers: Dict[str, str], verify_ssl: bool) -> None:
        self._emit_status("connecting", url)
        ssl_ctx = None
        if url.lower().startswith("wss://") and not verify_ssl:
            ssl_ctx = ssl.create_default_context()
            ssl_ctx.check_hostname = False
            ssl_ctx.verify_mode = ssl.CERT_NONE

        kwargs: Dict[str, Any] = {}
        if headers:
            kwargs["additional_headers"] = headers
        if ssl_ctx is not None:
            kwargs["ssl"] = ssl_ctx

        try:
            async with websockets.connect(url, **kwargs) as ws:
                self._ws = ws
                self.connected = True
                self._emit_status("connected", url)
                self._emit_msg("sys", f"Connected to {url}")

                recv_task = asyncio.create_task(self._recv_loop(ws))
                stop_task = asyncio.create_task(self._stop_event.wait())  # type: ignore
                done, pending = await asyncio.wait(
                    {recv_task, stop_task}, return_when=asyncio.FIRST_COMPLETED
                )
                for t in pending:
                    t.cancel()
                for t in done:
                    if t is recv_task and t.exception():
                        raise t.exception()  # type: ignore
        except asyncio.CancelledError:
            pass
        except Exception as exc:
            if self.on_error:
                self.on_error(f"{type(exc).__name__}: {exc}")
            self._emit_msg("sys", f"Error: {exc}")
        finally:
            self.connected = False
            self._ws = None
            self._emit_status("disconnected", url)
            self._emit_msg("sys", "Disconnected")

    async def _recv_loop(self, ws: Any) -> None:
        async for msg in ws:
            if isinstance(msg, bytes):
                text = f"<binary {len(msg)}B> {msg.hex(' ')}"
            else:
                text = str(msg)
            self._emit_msg("recv", text)

    def send(self, payload: str) -> bool:
        if not self.connected or self._ws is None or self._loop is None:
            return False

        async def _do_send() -> None:
            await self._ws.send(payload)
            self._emit_msg("sent", payload)

        asyncio.run_coroutine_threadsafe(_do_send(), self._loop)
        return True

    def disconnect(self) -> None:
        if self._loop is not None and self._stop_event is not None:
            try:
                self._loop.call_soon_threadsafe(self._stop_event.set)
            except Exception:
                pass
        if self._thread is not None and self._thread.is_alive() and threading.current_thread() is not self._thread:
            self._thread.join(timeout=2.0)
        self.connected = False
        self._ws = None


def ws_send_and_receive(
    url: str, message: str, timeout: float = 5.0, headers: Optional[Dict[str, str]] = None, verify_ssl: bool = True
) -> Dict[str, Any]:
    """One-shot real WebSocket connect -> send -> wait for reply -> close (useful for CLI/MCP/tests)."""
    if websockets is None:
        return {"ok": False, "error": "websockets not installed"}

    async def _run() -> Dict[str, Any]:
        ssl_ctx = None
        if url.lower().startswith("wss://") and not verify_ssl:
            ssl_ctx = ssl.create_default_context()
            ssl_ctx.check_hostname = False
            ssl_ctx.verify_mode = ssl.CERT_NONE
        kwargs: Dict[str, Any] = {}
        if headers:
            kwargs["additional_headers"] = headers
        if ssl_ctx is not None:
            kwargs["ssl"] = ssl_ctx
        start = time.perf_counter()
        async with websockets.connect(url, open_timeout=timeout, **kwargs) as ws:
            await ws.send(message)
            reply = await asyncio.wait_for(ws.recv(), timeout=timeout)
            elapsed = (time.perf_counter() - start) * 1000.0
            return {
                "ok": True,
                "sent": message,
                "received": reply.decode("utf-8", errors="replace") if isinstance(reply, bytes) else str(reply),
                "elapsed_ms": round(elapsed, 2),
            }

    try:
        return asyncio.run(_run())
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


# =============================================================================
# Real Socket.IO (Engine.IO v4 / Socket.IO v4) Client Session
# =============================================================================


class SocketIOSession:
    """
    Real Engine.IO v4 / Socket.IO v4 client over HTTP+WebSocket:
    1. Performs HTTP polling handshake (`/socket.io/?EIO=4&transport=polling`) or direct WS upgrade.
    2. Upgrades to WebSocket (`transport=websocket`), handles `0` open, `2` ping -> `3` pong,
       sends `40` namespace connect, decodes `42["event", data]` events, and emits events cleanly.
    """

    def __init__(
        self,
        on_status: Optional[Callable[[str, str], None]] = None,
        on_event: Optional[Callable[[str, str, str, str], None]] = None,
        on_error: Optional[Callable[[str], None]] = None,
    ) -> None:
        self.on_status = on_status
        self.on_event = on_event  # (direction: sent|recv|sys, event_name, payload_str, timestamp)
        self.on_error = on_error
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._thread: Optional[threading.Thread] = None
        self._ws: Any = None
        self._stop_event: Optional[asyncio.Event] = None
        self.connected = False
        self.namespace = "/"

    def _emit_status(self, state: str, detail: str = "") -> None:
        if self.on_status:
            self.on_status(state, detail)

    def _emit_evt(self, direction: str, event_name: str, payload: str) -> None:
        if self.on_event:
            self.on_event(direction, event_name, payload, utc_now_iso())

    def connect(
        self,
        url: str,
        namespace: str = "/",
        headers: Optional[Dict[str, str]] = None,
        verify_ssl: bool = True,
    ) -> None:
        if websockets is None:
            if self.on_error:
                self.on_error("websockets library is not installed.")
            return
        self.disconnect()
        self.namespace = namespace.strip() or "/"
        if not self.namespace.startswith("/"):
            self.namespace = "/" + self.namespace

        def _runner() -> None:
            self._loop = asyncio.new_event_loop()
            asyncio.set_event_loop(self._loop)
            self._stop_event = asyncio.Event()
            try:
                self._loop.run_until_complete(self._run(url.strip(), headers or {}, verify_ssl))
            finally:
                try:
                    self._loop.close()
                except Exception:
                    pass
                self._loop = None

        self._thread = threading.Thread(target=_runner, daemon=True, name="CurocX-SIO")
        self._thread.start()

    async def _run(self, raw_url: str, headers: Dict[str, str], verify_ssl: bool) -> None:
        self._emit_status("connecting", raw_url)
        normalized = _ensure_url_scheme(raw_url, "http")
        parsed = urllib.parse.urlsplit(normalized)
        http_scheme = "https" if parsed.scheme in ("https", "wss") else "http"
        ws_scheme = "wss" if parsed.scheme in ("https", "wss") else "ws"
        base_path = parsed.path.rstrip("/")
        if not base_path.endswith("/socket.io"):
            sio_path = f"{base_path}/socket.io/"
        else:
            sio_path = f"{base_path}/"

        # Step 1: Try real Engine.IO v4 HTTP handshake to get SID (falls back to direct WS if server skips polling)
        sid = None
        http_handshake_url = urllib.parse.urlunsplit(
            (http_scheme, parsed.netloc, sio_path, "EIO=4&transport=polling", "")
        )
        try:
            async with httpx.AsyncClient(verify=verify_ssl, timeout=6.0) as client:
                r = await client.get(http_handshake_url, headers=headers)
                if r.status_code == 200 and r.text.startswith("0"):
                    open_info = json.loads(r.text[1:])
                    sid = open_info.get("sid")
                    self._emit_evt("sys", "handshake", f"Engine.IO v4 HTTP handshake OK (sid={sid})")
        except Exception:
            sid = None

        ws_query = f"EIO=4&transport=websocket{f'&sid={sid}' if sid else ''}"
        ws_url = urllib.parse.urlunsplit((ws_scheme, parsed.netloc, sio_path, ws_query, ""))

        ssl_ctx = None
        if ws_scheme == "wss" and not verify_ssl:
            ssl_ctx = ssl.create_default_context()
            ssl_ctx.check_hostname = False
            ssl_ctx.verify_mode = ssl.CERT_NONE

        kwargs: Dict[str, Any] = {}
        if headers:
            kwargs["additional_headers"] = headers
        if ssl_ctx is not None:
            kwargs["ssl"] = ssl_ctx

        try:
            async with websockets.connect(ws_url, **kwargs) as ws:
                self._ws = ws
                if sid:
                    # Complete Engine.IO probe/upgrade handshake
                    await ws.send("2probe")
                    probe_reply = await asyncio.wait_for(ws.recv(), timeout=5.0)
                    if probe_reply == "3probe":
                        await ws.send("5")
                # Socket.IO namespace connect packet
                connect_pkt = "40" if self.namespace == "/" else f"40{self.namespace},"
                await ws.send(connect_pkt)

                self.connected = True
                self._emit_status("connected", f"{raw_url} ({self.namespace})")
                self._emit_evt("sys", "connect", f"Connected to Socket.IO namespace {self.namespace}")

                recv_task = asyncio.create_task(self._recv_loop(ws))
                stop_task = asyncio.create_task(self._stop_event.wait())  # type: ignore
                done, pending = await asyncio.wait(
                    {recv_task, stop_task}, return_when=asyncio.FIRST_COMPLETED
                )
                for t in pending:
                    t.cancel()
                for t in done:
                    if t is recv_task and t.exception():
                        raise t.exception()  # type: ignore
        except asyncio.CancelledError:
            pass
        except Exception as exc:
            if self.on_error:
                self.on_error(f"{type(exc).__name__}: {exc}")
            self._emit_evt("sys", "error", str(exc))
        finally:
            self.connected = False
            self._ws = None
            self._emit_status("disconnected", raw_url)
            self._emit_evt("sys", "disconnect", "Disconnected")

    async def _recv_loop(self, ws: Any) -> None:
        async for raw_msg in ws:
            msg = raw_msg.decode("utf-8", errors="replace") if isinstance(raw_msg, bytes) else str(raw_msg)
            if msg == "2":
                # Engine.IO ping -> respond with pong
                await ws.send("3")
            elif msg.startswith("0"):
                self._emit_evt("sys", "eio:open", msg[1:])
            elif msg.startswith("40"):
                self._emit_evt("sys", "sio:connected", msg[2:] or "OK")
            elif msg.startswith("41"):
                self._emit_evt("sys", "sio:disconnect", msg[2:])
            elif msg.startswith("42"):
                body = msg[2:]
                # Strip optional namespace prefix e.g. /chat,[...]
                if body.startswith("/") and "," in body:
                    _, body = body.split(",", 1)
                try:
                    arr = json.loads(body)
                    if isinstance(arr, list) and arr:
                        ev_name = str(arr[0])
                        ev_data = arr[1] if len(arr) == 2 else arr[1:]
                        self._emit_evt("recv", ev_name, json.dumps(ev_data, indent=2, ensure_ascii=False))
                    else:
                        self._emit_evt("recv", "message", body)
                except Exception:
                    self._emit_evt("recv", "message", body)
            elif msg.startswith("44"):
                self._emit_evt("sys", "sio:error", msg[2:])
            else:
                self._emit_evt("recv", "raw", msg)

    def emit(self, event_name: str, payload: str = "") -> bool:
        if not self.connected or self._ws is None or self._loop is None:
            return False
        ev = event_name.strip() or "message"
        data_obj: Any = payload
        if payload.strip():
            try:
                data_obj = json.loads(payload)
            except Exception:
                data_obj = payload
        frame_body = json.dumps([ev, data_obj], ensure_ascii=False)
        prefix = "42" if self.namespace == "/" else f"42{self.namespace},"
        packet = f"{prefix}{frame_body}"

        async def _do_send() -> None:
            await self._ws.send(packet)
            self._emit_evt("sent", ev, json.dumps(data_obj, ensure_ascii=False) if not isinstance(data_obj, str) else data_obj)

        asyncio.run_coroutine_threadsafe(_do_send(), self._loop)
        return True

    def disconnect(self) -> None:
        if self._loop is not None and self._stop_event is not None:
            try:
                self._loop.call_soon_threadsafe(self._stop_event.set)
            except Exception:
                pass
        if self._thread is not None and self._thread.is_alive() and threading.current_thread() is not self._thread:
            self._thread.join(timeout=2.0)
        self.connected = False
        self._ws = None


# =============================================================================
# Real MQTT Client Session (paho-mqtt)
# =============================================================================


class MqttSession:
    """Real MQTT client backed by paho-mqtt (supports v3.1.1 & v5, TLS, auth, pub/sub)."""

    def __init__(
        self,
        on_status: Optional[Callable[[str, str], None]] = None,
        on_message: Optional[Callable[[str, str, str, int, bool, str], None]] = None,
        on_error: Optional[Callable[[str], None]] = None,
    ) -> None:
        self.on_status = on_status
        self.on_message = on_message  # (direction: pub|sub|sys, topic, payload, qos, retain, timestamp)
        self.on_error = on_error
        self._client: Any = None
        self.connected = False

    def _emit_status(self, state: str, detail: str = "") -> None:
        if self.on_status:
            self.on_status(state, detail)

    def _emit_msg(self, direction: str, topic: str, payload: str, qos: int = 0, retain: bool = False) -> None:
        if self.on_message:
            self.on_message(direction, topic, payload, qos, retain, utc_now_iso())

    def connect(
        self,
        broker: str,
        port: int = 1883,
        version: str = "v5",  # v3.1.1 | v5
        client_id: str = "",
        username: str = "",
        password: str = "",
        use_tls: bool = False,
        verify_ssl: bool = True,
        keepalive: int = 60,
    ) -> None:
        if paho_mqtt is None:
            if self.on_error:
                self.on_error("paho-mqtt is not installed.")
            return
        self.disconnect()

        host = broker.strip()
        if "://" in host:
            p = urllib.parse.urlsplit(host)
            if p.scheme in ("mqtts", "ssl", "tls"):
                use_tls = True
            host = p.hostname or host
            if p.port:
                port = p.port
        elif ":" in host:
            h_part, p_part = host.rsplit(":", 1)
            if p_part.isdigit():
                host = h_part
                port = int(p_part)

        proto = paho_mqtt.MQTTv5 if version == "v5" else paho_mqtt.MQTTv311
        cid = client_id.strip() or f"curocx-{uuid.uuid4().hex[:8]}"

        try:
            if hasattr(paho_mqtt, "CallbackAPIVersion"):
                client = paho_mqtt.Client(
                    callback_api_version=paho_mqtt.CallbackAPIVersion.VERSION2,
                    client_id=cid,
                    protocol=proto,
                )

                def _on_connect(_c: Any, _ud: Any, _flags: Any, rc: Any, _props: Any = None) -> None:
                    rc_val = getattr(rc, "value", rc)
                    if rc_val == 0 or str(rc) == "Success":
                        self.connected = True
                        self._emit_status("connected", f"{host}:{port}")
                        self._emit_msg("sys", "$SYS", f"Connected to {host}:{port} ({version}, id={cid})")
                    else:
                        self.connected = False
                        self._emit_status("disconnected", str(rc))
                        if self.on_error:
                            self.on_error(f"MQTT connect failed: {rc}")

                def _on_disconnect(_c: Any, _ud: Any, _flags: Any, rc: Any = 0, _props: Any = None) -> None:
                    self.connected = False
                    self._emit_status("disconnected", f"{host}:{port}")
                    self._emit_msg("sys", "$SYS", f"Disconnected ({rc})")

            else:
                client = paho_mqtt.Client(client_id=cid, protocol=proto)

                def _on_connect(_c: Any, _ud: Any, _flags: Any, rc: Any) -> None:  # type: ignore
                    if rc == 0:
                        self.connected = True
                        self._emit_status("connected", f"{host}:{port}")
                        self._emit_msg("sys", "$SYS", f"Connected to {host}:{port}")
                    else:
                        self.connected = False
                        self._emit_status("disconnected", f"rc={rc}")

                def _on_disconnect(_c: Any, _ud: Any, rc: Any = 0) -> None:  # type: ignore
                    self.connected = False
                    self._emit_status("disconnected", f"{host}:{port}")

            def _on_message(_c: Any, _ud: Any, msg: Any) -> None:
                try:
                    text = msg.payload.decode("utf-8")
                except Exception:
                    text = msg.payload.hex(" ")
                self._emit_msg("sub", msg.topic, text, int(msg.qos), bool(msg.retain))

            client.on_connect = _on_connect
            client.on_disconnect = _on_disconnect
            client.on_message = _on_message

            if username:
                client.username_pw_set(username, password)
            if use_tls:
                ctx = ssl.create_default_context()
                if not verify_ssl:
                    ctx.check_hostname = False
                    ctx.verify_mode = ssl.CERT_NONE
                client.tls_set_context(ctx)

            self._client = client
            self._emit_status("connecting", f"{host}:{port}")
            client.connect_async(host, int(port), keepalive=int(keepalive))
            client.loop_start()
        except Exception as exc:
            if self.on_error:
                self.on_error(f"{type(exc).__name__}: {exc}")
            self._emit_status("disconnected", str(exc))

    def subscribe(self, topic: str, qos: int = 0) -> bool:
        if not self._client or not topic.strip():
            return False
        self._client.subscribe(topic.strip(), qos=int(qos))
        self._emit_msg("sys", topic.strip(), f"Subscribed (QoS {qos})", int(qos))
        return True

    def unsubscribe(self, topic: str) -> bool:
        if not self._client or not topic.strip():
            return False
        self._client.unsubscribe(topic.strip())
        self._emit_msg("sys", topic.strip(), "Unsubscribed")
        return True

    def publish(self, topic: str, payload: str, qos: int = 0, retain: bool = False) -> bool:
        if not self._client or not topic.strip():
            return False
        self._client.publish(topic.strip(), payload=payload, qos=int(qos), retain=bool(retain))
        self._emit_msg("pub", topic.strip(), payload, int(qos), bool(retain))
        return True

    def disconnect(self) -> None:
        if self._client is not None:
            try:
                self._client.disconnect()
                self._client.loop_stop()
            except Exception:
                pass
            self._client = None
        self.connected = False


# =============================================================================
# Import / Export: cURL & Postman Collection v2.1
# =============================================================================


def import_curl(curl_command: str) -> ApiRequest:
    """Parse a real cURL command string into an ApiRequest."""
    cleaned = curl_command.strip()
    # Join shell line continuations (`\` or Windows `^`)
    cleaned = re.sub(r"\\\r?\n", " ", cleaned)
    cleaned = re.sub(r"\^\r?\n", " ", cleaned)

    tokens = shlex.split(cleaned, posix=True)
    if tokens and tokens[0].lower() in ("curl", "curl.exe"):
        tokens = tokens[1:]

    method: Optional[str] = None
    url = ""
    headers: List[Dict[str, Any]] = []
    cookies: List[Dict[str, Any]] = []
    data_chunks: List[str] = []
    urlencoded_rows: List[Dict[str, Any]] = []
    form_rows: List[Dict[str, Any]] = []
    auth = AuthConfig()
    settings = RequestSettings()
    force_get = False

    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if tok in ("-X", "--request") and i + 1 < len(tokens):
            method = tokens[i + 1].upper()
            i += 2
        elif tok in ("-H", "--header") and i + 1 < len(tokens):
            hdr = tokens[i + 1]
            if ":" in hdr:
                k, v = hdr.split(":", 1)
                k_clean, v_clean = k.strip(), v.strip()
                if k_clean.lower() == "authorization" and v_clean.lower().startswith("bearer "):
                    auth = AuthConfig(type="bearer", bearer_token=v_clean[7:].strip())
                else:
                    headers.append({"key": k_clean, "value": v_clean, "enabled": True, "description": ""})
            i += 2
        elif tok in ("-d", "--data", "--data-raw", "--data-ascii", "--data-binary") and i + 1 < len(tokens):
            data_chunks.append(tokens[i + 1])
            i += 2
        elif tok == "--data-urlencode" and i + 1 < len(tokens):
            item = tokens[i + 1]
            if "=" in item:
                k, v = item.split("=", 1)
                urlencoded_rows.append({"key": k, "value": v, "enabled": True, "description": ""})
            else:
                data_chunks.append(item)
            i += 2
        elif tok in ("-F", "--form") and i + 1 < len(tokens):
            item = tokens[i + 1]
            if "=" in item:
                k, v = item.split("=", 1)
                if v.startswith("@"):
                    form_rows.append({"key": k, "value": v[1:], "type": "file", "enabled": True})
                else:
                    form_rows.append({"key": k, "value": v, "type": "text", "enabled": True})
            i += 2
        elif tok in ("-u", "--user") and i + 1 < len(tokens):
            up = tokens[i + 1]
            u, _, p = up.partition(":")
            auth = AuthConfig(type="basic", username=u, password=p)
            i += 2
        elif tok in ("-A", "--user-agent") and i + 1 < len(tokens):
            headers.append({"key": "User-Agent", "value": tokens[i + 1], "enabled": True, "description": ""})
            i += 2
        elif tok in ("-b", "--cookie") and i + 1 < len(tokens):
            for part in tokens[i + 1].split(";"):
                if "=" in part:
                    ck, cv = part.split("=", 1)
                    cookies.append({"key": ck.strip(), "value": cv.strip(), "enabled": True})
            i += 2
        elif tok in ("-k", "--insecure"):
            settings.verify_ssl = False
            i += 1
        elif tok in ("-L", "--location"):
            settings.follow_redirects = True
            i += 1
        elif tok in ("-G", "--get"):
            force_get = True
            i += 1
        elif tok == "--url" and i + 1 < len(tokens):
            url = tokens[i + 1]
            i += 2
        elif tok.startswith("-"):
            # Skip unknown flag; if it looks like flag with value, avoid swallowing URL
            i += 1
        else:
            if not url:
                url = tok
            i += 1

    # Extract query params from URL cleanly
    params: List[Dict[str, Any]] = []
    clean_url = url
    if url:
        parsed = urllib.parse.urlsplit(url)
        if parsed.query:
            for k, v in urllib.parse.parse_qsl(parsed.query, keep_blank_values=True):
                params.append({"key": k, "value": v, "enabled": True, "description": ""})
            clean_url = urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, parsed.path, "", parsed.fragment))

    body = BodyConfig()
    if form_rows:
        body = BodyConfig(mode="form-data", form_data=form_rows)
    elif urlencoded_rows and not data_chunks:
        body = BodyConfig(mode="urlencoded", urlencoded=urlencoded_rows)
    elif data_chunks:
        joined = "&".join(data_chunks)
        ct_header = next((h["value"].lower() for h in headers if h["key"].lower() == "content-type"), "")
        if "application/x-www-form-urlencoded" in ct_header:
            rows = [
                {"key": k, "value": v, "enabled": True, "description": ""}
                for k, v in urllib.parse.parse_qsl(joined, keep_blank_values=True)
            ]
            body = BodyConfig(mode="urlencoded", urlencoded=rows)
        else:
            raw_type = "text"
            if "json" in ct_header or joined.strip().startswith(("{", "[")):
                raw_type = "json"
            elif "xml" in ct_header:
                raw_type = "xml"
            elif "html" in ct_header:
                raw_type = "html"
            body = BodyConfig(mode="raw", raw=joined, raw_type=raw_type)

    if force_get:
        final_method = "GET"
    elif method:
        final_method = method
    elif body.mode != "none":
        final_method = "POST"
    else:
        final_method = "GET"

    req_name = urllib.parse.urlsplit(clean_url).path.strip("/") or clean_url or "Imported cURL"
    return ApiRequest(
        name=req_name[:60],
        protocol="http",
        method=final_method,
        url=clean_url,
        params=params,
        headers=headers,
        cookies=cookies,
        auth=auth,
        body=body,
        settings=settings,
    )


def _sh_quote(val: str) -> str:
    return "'" + val.replace("'", "'\"'\"'") + "'"


def export_curl(request: ApiRequest, variables: Optional[Dict[str, str]] = None) -> str:
    """Export an ApiRequest to a clean, runnable cURL command."""
    env = variables or {}
    method = (request.method or "GET").upper()
    if request.protocol == "graphql":
        method = "POST"

    url = substitute_vars(request.url.strip(), env)
    q_pairs = [
        (substitute_vars(str(p["key"]), env), substitute_vars(str(p.get("value", "")), env))
        for p in request.params
        if p.get("enabled", True) and str(p.get("key", "")).strip()
    ]
    if request.auth.type == "apikey" and request.auth.api_key_in == "query" and request.auth.api_key_name:
        q_pairs.append(
            (substitute_vars(request.auth.api_key_name, env), substitute_vars(request.auth.api_key_value, env))
        )
    full_url = _build_url_with_params(url, q_pairs)

    parts: List[str] = ["curl", "-X", method, _sh_quote(full_url)]
    if not request.settings.verify_ssl:
        parts.append("-k")
    if request.settings.follow_redirects:
        parts.append("-L")

    # Headers
    has_auth_header = False
    has_ct_header = False
    for h in request.headers:
        if h.get("enabled", True) and str(h.get("key", "")).strip():
            k = substitute_vars(str(h["key"]).strip(), env)
            v = substitute_vars(str(h.get("value", "")), env)
            if k.lower() == "authorization":
                has_auth_header = True
            if k.lower() == "content-type":
                has_ct_header = True
            parts.extend(["-H", _sh_quote(f"{k}: {v}")])

    # Auth
    if request.auth.type == "bearer" and request.auth.bearer_token and not has_auth_header:
        parts.extend(["-H", _sh_quote(f"Authorization: Bearer {substitute_vars(request.auth.bearer_token, env)}")])
    elif request.auth.type == "oauth2" and request.auth.oauth2_access_token and not has_auth_header:
        pref = substitute_vars(request.auth.oauth2_header_prefix or "Bearer", env)
        tok = substitute_vars(request.auth.oauth2_access_token, env)
        parts.extend(["-H", _sh_quote(f"Authorization: {pref} {tok}")])
    elif request.auth.type == "basic" and request.auth.username:
        u = substitute_vars(request.auth.username, env)
        p = substitute_vars(request.auth.password, env)
        parts.extend(["-u", _sh_quote(f"{u}:{p}")])
    elif request.auth.type == "apikey" and request.auth.api_key_in == "header" and request.auth.api_key_name:
        ak = substitute_vars(request.auth.api_key_name, env)
        av = substitute_vars(request.auth.api_key_value, env)
        parts.extend(["-H", _sh_quote(f"{ak}: {av}")])

    # Cookies
    c_pairs = [
        f"{substitute_vars(str(c['key']), env)}={substitute_vars(str(c.get('value', '')), env)}"
        for c in request.cookies
        if c.get("enabled", True) and str(c.get("key", "")).strip()
    ]
    if c_pairs:
        parts.extend(["-b", _sh_quote("; ".join(c_pairs))])

    # Body
    mode = "graphql" if request.protocol == "graphql" else (request.body.mode or "none")
    if mode == "raw" and request.body.raw:
        if not has_ct_header:
            ct = RAW_CONTENT_TYPES.get(request.body.raw_type, "text/plain")
            parts.extend(["-H", _sh_quote(f"Content-Type: {ct}")])
        parts.extend(["--data-raw", _sh_quote(substitute_vars(request.body.raw, env))])
    elif mode == "urlencoded":
        for row in request.body.urlencoded:
            if row.get("enabled", True) and str(row.get("key", "")).strip():
                k = substitute_vars(str(row["key"]), env)
                v = substitute_vars(str(row.get("value", "")), env)
                parts.extend(["--data-urlencode", _sh_quote(f"{k}={v}")])
    elif mode == "form-data":
        for row in request.body.form_data:
            if row.get("enabled", True) and str(row.get("key", "")).strip():
                k = substitute_vars(str(row["key"]), env)
                v = substitute_vars(str(row.get("value", "")), env)
                prefix = "@" if row.get("type") == "file" else ""
                parts.extend(["-F", _sh_quote(f"{k}={prefix}{v}")])
    elif mode == "binary" and request.body.binary_path:
        parts.extend(["--data-binary", _sh_quote(f"@{substitute_vars(request.body.binary_path, env)}")])
    elif mode == "graphql":
        if not has_ct_header:
            parts.extend(["-H", _sh_quote("Content-Type: application/json")])
        gql_vars = {}
        try:
            if request.body.graphql_variables.strip():
                gql_vars = json.loads(substitute_vars(request.body.graphql_variables, env))
        except Exception:
            pass
        payload = json.dumps(
            {"query": substitute_vars(request.body.graphql_query, env), "variables": gql_vars},
            ensure_ascii=False,
        )
        parts.extend(["--data-raw", _sh_quote(payload)])

    return " ".join(parts)


def _pm_auth_to_core(pm_auth: Optional[Dict[str, Any]]) -> AuthConfig:
    if not pm_auth or not isinstance(pm_auth, dict):
        return AuthConfig()
    atype = str(pm_auth.get("type", "noauth")).lower()
    if atype in ("noauth", "none"):
        return AuthConfig(type="none")

    def _kv(items: Any) -> Dict[str, str]:
        if isinstance(items, dict):
            return {str(k): str(v) for k, v in items.items()}
        out: Dict[str, str] = {}
        for row in items or []:
            if isinstance(row, dict) and "key" in row:
                out[str(row["key"])] = str(row.get("value", ""))
        return out

    if atype == "bearer":
        kv = _kv(pm_auth.get("bearer"))
        return AuthConfig(type="bearer", bearer_token=kv.get("token", ""))
    if atype == "basic":
        kv = _kv(pm_auth.get("basic"))
        return AuthConfig(type="basic", username=kv.get("username", ""), password=kv.get("password", ""))
    if atype == "digest":
        kv = _kv(pm_auth.get("digest"))
        return AuthConfig(type="digest", username=kv.get("username", ""), password=kv.get("password", ""))
    if atype == "apikey":
        kv = _kv(pm_auth.get("apikey"))
        return AuthConfig(
            type="apikey",
            api_key_name=kv.get("key", ""),
            api_key_value=kv.get("value", ""),
            api_key_in=kv.get("in", "header"),
        )
    if atype == "oauth2":
        kv = _kv(pm_auth.get("oauth2"))
        return AuthConfig(
            type="oauth2",
            oauth2_access_token=kv.get("accessToken", ""),
            oauth2_header_prefix=kv.get("headerPrefix", "Bearer"),
        )
    return AuthConfig()


def _core_auth_to_pm(auth: AuthConfig) -> Dict[str, Any]:
    t = (auth.type or "none").lower()
    if t == "none":
        return {"type": "noauth"}
    if t == "bearer":
        return {"type": "bearer", "bearer": [{"key": "token", "value": auth.bearer_token, "type": "string"}]}
    if t == "basic":
        return {
            "type": "basic",
            "basic": [
                {"key": "username", "value": auth.username, "type": "string"},
                {"key": "password", "value": auth.password, "type": "string"},
            ],
        }
    if t == "digest":
        return {
            "type": "digest",
            "digest": [
                {"key": "username", "value": auth.username, "type": "string"},
                {"key": "password", "value": auth.password, "type": "string"},
            ],
        }
    if t == "apikey":
        return {
            "type": "apikey",
            "apikey": [
                {"key": "key", "value": auth.api_key_name, "type": "string"},
                {"key": "value", "value": auth.api_key_value, "type": "string"},
                {"key": "in", "value": auth.api_key_in, "type": "string"},
            ],
        }
    if t == "oauth2":
        return {
            "type": "oauth2",
            "oauth2": [
                {"key": "accessToken", "value": auth.oauth2_access_token, "type": "string"},
                {"key": "headerPrefix", "value": auth.oauth2_header_prefix, "type": "string"},
            ],
        }
    return {"type": "noauth"}


def import_postman_v21(
    data: Union[str, Dict[str, Any]], store: Optional[ApiStudioStore] = None
) -> Dict[str, Any]:
    """Import a Postman Collection v2.1 JSON into ApiRequests (and optionally persist into SQLite)."""
    obj = json.loads(data) if isinstance(data, str) else data
    info = obj.get("info") or {}
    col_name = info.get("name") or "Imported Collection"
    col_desc = info.get("description") or ""
    if isinstance(col_desc, dict):
        col_desc = col_desc.get("content", "")
    col_auth = _pm_auth_to_core(obj.get("auth"))

    requests_out: List[ApiRequest] = []

    def _walk(items: List[Dict[str, Any]], prefix: str = "") -> None:
        for item in items or []:
            name = item.get("name") or "Untitled Request"
            full_name = f"{prefix} / {name}" if prefix else name
            if "item" in item and isinstance(item["item"], list):
                _walk(item["item"], full_name)
                continue
            pm_req = item.get("request")
            if not pm_req:
                continue
            if isinstance(pm_req, str):
                requests_out.append(ApiRequest(name=full_name, method="GET", url=pm_req))
                continue

            method = str(pm_req.get("method", "GET")).upper()
            url_field = pm_req.get("url")
            url_str = ""
            params: List[Dict[str, Any]] = []
            if isinstance(url_field, str):
                url_str = url_field
            elif isinstance(url_field, dict):
                url_str = url_field.get("raw", "")
                if not url_str:
                    proto = url_field.get("protocol", "http")
                    host = ".".join(url_field.get("host") or []) if isinstance(url_field.get("host"), list) else str(url_field.get("host", ""))
                    path = "/".join(url_field.get("path") or []) if isinstance(url_field.get("path"), list) else str(url_field.get("path", ""))
                    url_str = f"{proto}://{host}/{path}" if host else path
                for q in url_field.get("query") or []:
                    params.append({
                        "key": str(q.get("key", "")),
                        "value": str(q.get("value", "")),
                        "enabled": not bool(q.get("disabled", False)),
                        "description": str(q.get("description", "")),
                    })
                # Strip query from url_str if query list exists so we don't duplicate
                if params and "?" in url_str:
                    url_str = url_str.split("?", 1)[0]

            headers: List[Dict[str, Any]] = []
            for h in pm_req.get("header") or []:
                headers.append({
                    "key": str(h.get("key", "")),
                    "value": str(h.get("value", "")),
                    "enabled": not bool(h.get("disabled", False)),
                    "description": str(h.get("description", "")),
                })

            auth = _pm_auth_to_core(pm_req.get("auth")) if pm_req.get("auth") else col_auth

            pm_body = pm_req.get("body") or {}
            bmode = str(pm_body.get("mode", "none")).lower()
            protocol = "http"
            body = BodyConfig()
            if bmode == "raw":
                lang = ((pm_body.get("options") or {}).get("raw") or {}).get("language", "json")
                body = BodyConfig(mode="raw", raw=str(pm_body.get("raw", "")), raw_type=lang)
            elif bmode == "urlencoded":
                rows = [
                    {
                        "key": str(r.get("key", "")),
                        "value": str(r.get("value", "")),
                        "enabled": not bool(r.get("disabled", False)),
                    }
                    for r in (pm_body.get("urlencoded") or [])
                ]
                body = BodyConfig(mode="urlencoded", urlencoded=rows)
            elif bmode == "formdata":
                rows = [
                    {
                        "key": str(r.get("key", "")),
                        "value": str(r.get("src", "") if r.get("type") == "file" else r.get("value", "")),
                        "type": str(r.get("type", "text")),
                        "enabled": not bool(r.get("disabled", False)),
                    }
                    for r in (pm_body.get("formdata") or [])
                ]
                body = BodyConfig(mode="form-data", form_data=rows)
            elif bmode == "file":
                body = BodyConfig(mode="binary", binary_path=str((pm_body.get("file") or {}).get("src", "")))
            elif bmode == "graphql":
                gql = pm_body.get("graphql") or {}
                protocol = "graphql"
                body = BodyConfig(
                    mode="graphql",
                    graphql_query=str(gql.get("query", "")),
                    graphql_variables=str(gql.get("variables", "")),
                )

            requests_out.append(
                ApiRequest(
                    name=full_name,
                    protocol=protocol,
                    method=method,
                    url=url_str,
                    params=params,
                    headers=headers,
                    auth=auth,
                    body=body,
                )
            )

    _walk(obj.get("item") or [])

    if store is not None:
        col = store.create_collection(col_name, col_desc)
        saved = [store.save_request(r, col["id"]) for r in requests_out]
        col["requests"] = saved
        return col

    return {
        "name": col_name,
        "description": col_desc,
        "requests": [r.to_dict() for r in requests_out],
    }


def export_postman_v21(collection_id_or_name: str, store: ApiStudioStore) -> Dict[str, Any]:
    """Export a local collection as a valid Postman Collection v2.1 JSON dict."""
    col = store.get_collection(collection_id_or_name)
    if not col:
        raise ValueError(f"Collection not found: {collection_id_or_name}")

    items: List[Dict[str, Any]] = []
    for req_dict in col.get("requests") or []:
        req = ApiRequest.from_dict(req_dict)
        parsed = urllib.parse.urlsplit(req.url)
        query_items = [
            {
                "key": str(p.get("key", "")),
                "value": str(p.get("value", "")),
                "disabled": not bool(p.get("enabled", True)),
            }
            for p in req.params
            if str(p.get("key", "")).strip()
        ]
        full_raw_url = _build_url_with_params(
            req.url,
            [(q["key"], q["value"]) for q in query_items if not q["disabled"]],
        )
        url_obj: Dict[str, Any] = {
            "raw": full_raw_url,
            "protocol": parsed.scheme or "http",
            "host": parsed.hostname.split(".") if parsed.hostname else [],
            "path": [seg for seg in parsed.path.split("/") if seg],
            "query": query_items,
        }
        if parsed.port:
            url_obj["port"] = str(parsed.port)

        pm_headers = [
            {
                "key": str(h.get("key", "")),
                "value": str(h.get("value", "")),
                "disabled": not bool(h.get("enabled", True)),
            }
            for h in req.headers
            if str(h.get("key", "")).strip()
        ]

        pm_body: Dict[str, Any] = {"mode": "none"}
        if req.protocol == "graphql" or req.body.mode == "graphql":
            pm_body = {
                "mode": "graphql",
                "graphql": {
                    "query": req.body.graphql_query,
                    "variables": req.body.graphql_variables,
                },
            }
        elif req.body.mode == "raw":
            pm_body = {
                "mode": "raw",
                "raw": req.body.raw,
                "options": {"raw": {"language": req.body.raw_type}},
            }
        elif req.body.mode == "urlencoded":
            pm_body = {
                "mode": "urlencoded",
                "urlencoded": [
                    {
                        "key": str(r.get("key", "")),
                        "value": str(r.get("value", "")),
                        "disabled": not bool(r.get("enabled", True)),
                    }
                    for r in req.body.urlencoded
                ],
            }
        elif req.body.mode == "form-data":
            pm_body = {
                "mode": "formdata",
                "formdata": [
                    {
                        "key": str(r.get("key", "")),
                        "type": r.get("type", "text"),
                        ("src" if r.get("type") == "file" else "value"): str(r.get("value", "")),
                        "disabled": not bool(r.get("enabled", True)),
                    }
                    for r in req.body.form_data
                ],
            }
        elif req.body.mode == "binary":
            pm_body = {"mode": "file", "file": {"src": req.body.binary_path}}

        items.append({
            "name": req.name,
            "request": {
                "method": req.method,
                "header": pm_headers,
                "auth": _core_auth_to_pm(req.auth),
                "body": pm_body,
                "url": url_obj,
            },
            "response": [],
        })

    return {
        "info": {
            "_postman_id": col["id"],
            "name": col["name"],
            "description": col.get("description", ""),
            "schema": "https://schema.getpostman.com/json/collection/v2.1.0/collection.json",
        },
        "item": items,
    }


# =============================================================================
# Collection Runner & Unified CurocX Core Facade
# =============================================================================


class ApiStudioEngine:
    """
    Merge-ready headless engine for CurocX Core, CLI, MCP Server, and PySide6 GUI.
    """

    def __init__(self, db_path: Union[str, Path, None] = None) -> None:
        self.store = ApiStudioStore(db_path=db_path)

    def get_variables(self, env_id_or_name: Optional[str] = None) -> Dict[str, str]:
        if env_id_or_name:
            env = self.store.get_environment(env_id_or_name)
        else:
            env = self.store.get_active_environment()
        return dict(env["variables"]) if env else {}

    def send(
        self,
        request: Union[ApiRequest, Dict[str, Any]],
        env_id_or_name: Optional[str] = None,
        extra_vars: Optional[Dict[str, str]] = None,
        save_history: bool = True,
    ) -> ApiResponse:
        req = request if isinstance(request, ApiRequest) else ApiRequest.from_dict(request)
        variables = self.get_variables(env_id_or_name)
        if extra_vars:
            variables.update(extra_vars)

        if req.protocol == "grpc":
            return execute_grpc(
                url=req.url,
                service_method=req.extra.get("service_method", ""),
                payload=req.body.raw,
                payload_format=req.extra.get("payload_format", "utf8"),
                metadata=req.headers,
                auth=req.auth,
                settings=req.settings,
                variables=variables,
                store=self.store,
                save_history=save_history,
            )
        return execute_http(req, variables=variables, store=self.store, save_history=save_history)

    def run_collection(
        self,
        collection_id_or_name: str,
        env_id_or_name: Optional[str] = None,
        on_step: Optional[Callable[[int, int, Dict[str, Any]], None]] = None,
    ) -> Dict[str, Any]:
        col = self.store.get_collection(collection_id_or_name)
        if not col:
            raise ValueError(f"Collection not found: {collection_id_or_name}")

        variables = self.get_variables(env_id_or_name)
        reqs = col.get("requests") or []
        total = len(reqs)
        results: List[Dict[str, Any]] = []
        passed_reqs = 0
        failed_reqs = 0
        total_assertions = 0
        passed_assertions = 0
        total_ms = 0.0

        for idx, rdict in enumerate(reqs, start=1):
            req = ApiRequest.from_dict(rdict)
            resp = self.send(req, extra_vars=variables, save_history=True)
            # Propagate any pre-request resolved vars sequentially across the run
            if resp.resolved_vars:
                variables.update(resp.resolved_vars)

            assertions = resp.assertion_results or []
            a_pass = sum(1 for a in assertions if a.get("passed"))
            a_fail = len(assertions) - a_pass
            total_assertions += len(assertions)
            passed_assertions += a_pass

            req_passed = resp.ok and a_fail == 0 and not resp.error
            if req_passed:
                passed_reqs += 1
            else:
                failed_reqs += 1
            total_ms += resp.elapsed_ms

            step_result = {
                "index": idx,
                "request_id": req.id,
                "name": req.name,
                "protocol": req.protocol,
                "method": req.method,
                "url": resp.request_url or req.url,
                "status_code": resp.status_code,
                "elapsed_ms": resp.elapsed_ms,
                "size_bytes": resp.size_bytes,
                "passed": req_passed,
                "error": resp.error,
                "assertions_passed": a_pass,
                "assertions_total": len(assertions),
                "assertion_results": assertions,
            }
            results.append(step_result)
            if on_step:
                on_step(idx, total, step_result)

        return {
            "collection_id": col["id"],
            "collection_name": col["name"],
            "total_requests": total,
            "passed_requests": passed_reqs,
            "failed_requests": failed_reqs,
            "total_assertions": total_assertions,
            "passed_assertions": passed_assertions,
            "total_elapsed_ms": round(total_ms, 2),
            "all_passed": failed_reqs == 0,
            "results": results,
            "timestamp": utc_now_iso(),
        }
