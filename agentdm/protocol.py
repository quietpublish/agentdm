"""Validate incoming wire shape before dispatch can mutate a store.

Owner: JSON-RPC/MCP envelope validation, not tool policy or mailbox state.
Inputs: one decoded text line. Outputs: a typed message, no-op, or a bounded
protocol error with a safe request ID. No I/O or host dependencies. Notifications
never gain request authority; only cancellation is handled by this server.
"""
from dataclasses import dataclass
import json
import math
from typing import Any, Optional, Union

RequestId = Union[str, int]


def valid_request_id(value):
    return isinstance(value, str) or (isinstance(value, int) and not isinstance(value, bool))


@dataclass(frozen=True)
class Incoming:
    method: str
    request_id: Optional[RequestId]
    params: dict
    modern: bool                                        # carries 2026-07-28 metadata


class InvalidMessage(ValueError):
    def __init__(self, request_id, message, code=-32600, data=None):
        super().__init__(message)
        self.request_id = request_id
        self.code = code
        self.data = data


class InvalidToolNumber(InvalidMessage):
    """Keep the tool error response for clients that send nonstandard numeric literals."""


def decode_message(line: str) -> Optional[Incoming]:
    nonfinite = False

    def reject_constant(value):
        nonlocal nonfinite
        nonfinite = True
        return None

    def finite_float(text):
        value = float(text)
        return value if math.isfinite(value) else reject_constant(text)

    try:
        raw = json.loads(line, parse_constant=reject_constant, parse_float=finite_float)
    except (json.JSONDecodeError, ValueError, RecursionError):
        return None
    if not isinstance(raw, dict):
        return None
    supplied_id: Any = raw.get("id")
    rid = supplied_id if valid_request_id(supplied_id) else None
    if raw.get("jsonrpc") != "2.0" or not isinstance(raw.get("method"), str):
        raise InvalidMessage(rid, "invalid request envelope")
    method = raw["method"]
    if "id" in raw and rid is None:
        return None
    # Tool calls, initialization and ping are requests, not notifications.
    if rid is None and method != "notifications/cancelled":
        return None
    params = raw.get("params", {})
    if not isinstance(params, dict):
        raise InvalidMessage(rid, "params must be an object", -32602)
    if nonfinite:
        error = InvalidToolNumber if method == "tools/call" else InvalidMessage
        raise error(rid, "non-finite JSON number", -32602)
    if method == "tools/call":
        if params.get("arguments") is None:
            params["arguments"] = {}
        if not isinstance(params.get("name"), str) or not params["name"]:
            raise InvalidMessage(rid, "tool name must be a nonempty string", -32602)
        if not isinstance(params.get("arguments", {}), dict):
            raise InvalidMessage(rid, "tool arguments must be an object", -32602)
    modern = method != "notifications/cancelled" and _modern_request(rid, params)
    if method == "server/discover" and not modern:
        raise InvalidMessage(rid, f"server/discover needs _meta {META}protocolVersion", -32602)
    return Incoming(method, rid, params, modern)


MODERN_VERSION = "2026-07-28"                          # per-request _meta, no handshake
LEGACY_VERSIONS = ("2025-11-25", "2025-06-18", "2024-11-05")   # initialize handshake, newest first
META = "io.modelcontextprotocol/"
UNSUPPORTED_VERSION = -32022
JSON_TYPES = {"string": str, "boolean": bool, "array": list, "object": dict, "number": (int, float), "null": type(None)}


def _modern_request(rid, params):
    """True when a request carries 2026-07-28 metadata, False for a legacy one. Raises on an unusable claim."""
    meta = params.get("_meta")
    if not isinstance(meta, dict):
        return False
    if META + "protocolVersion" not in meta:
        if META + "clientCapabilities" in meta or META + "clientInfo" in meta:
            raise InvalidMessage(rid, f"_meta needs {META}protocolVersion", -32602)
        return False
    if meta[META + "protocolVersion"] != MODERN_VERSION:
        raise InvalidMessage(rid, "Unsupported protocol version", UNSUPPORTED_VERSION,
                             {"supported": [MODERN_VERSION], "requested": meta[META + "protocolVersion"]})
    if not isinstance(meta.get(META + "clientCapabilities"), dict):
        raise InvalidMessage(rid, f"_meta needs {META}clientCapabilities", -32602)
    return True


def argument_error(schema, arguments):
    """The first way arguments break a tool's published schema, in words an agent can act on; else None.

    Unknown names are refused: a silently dropped if_clear typo would record an unguarded claim.
    A stray _meta is transport metadata, never tool input.
    """
    known = schema["properties"]
    names = ", ".join(known) or "none"
    for name in schema.get("required", ()):
        if name not in arguments:
            return f"missing required argument {name!r} (arguments: {names})"
    for name, value in arguments.items():
        if name == "_meta":
            continue
        if name not in known:
            return f"unknown argument {name!r} (arguments: {names})"
        types = known[name]["type"]
        types = [types] if isinstance(types, str) else types
        if not any(isinstance(value, JSON_TYPES[t]) and (t == "boolean" or not isinstance(value, bool)) for t in types):
            return f"argument {name!r} must be {' or '.join(types)}"
        if "enum" in known[name] and value not in known[name]["enum"]:
            return f"argument {name!r} must be one of {', '.join(known[name]['enum'])}"
    return None
