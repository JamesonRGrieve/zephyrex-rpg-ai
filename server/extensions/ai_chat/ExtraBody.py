# SPDX-License-Identifier: AGPL-3.0-or-later
"""Extra request fields per endpoint (SillyTavern's "additional parameters"): a JSON object merged into
every request body sent to that endpoint, after the app's own fields. It can set what the app doesn't
send (``reasoning_effort: "none"``, say) or override a sampler; it never replaces the fields that carry
the conversation (the contract's ``reserved``).

The twin of client/src/features/models/extraBody.ts, held to contract/extra-body-cases.json.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

from zephyrex.extensions.ai_character.Contract import CONTRACT  # type: ignore[import-not-found]

EXTRA_BODY: dict[str, Any] = CONTRACT["extra_body"]


def extra_body_problem(value: Any) -> str | None:
    """Why ``value`` can't be kept as an endpoint's extra fields, or None."""
    if not isinstance(value, dict):
        return "Extra request fields are a JSON object"
    if len(value) > EXTRA_BODY["max_keys"]:
        return f"Extra request fields hold at most {EXTRA_BODY['max_keys']} fields"
    reserved = [key for key in value if key in EXTRA_BODY["reserved"]]
    if reserved:
        return f"Extra request fields can't set {', '.join(reserved)}"
    if len(json.dumps(value, separators=(",", ":"), ensure_ascii=False).encode()) > EXTRA_BODY["max_bytes"]:
        return f"Extra request fields are at most {EXTRA_BODY['max_bytes']} bytes"
    return None


def with_extra_body(body: Mapping[str, Any], extra: Mapping[str, Any] | None) -> dict[str, Any]:
    """The request body with the endpoint's extra fields merged in, never over the reserved ones."""
    merged = dict(body)
    for key, value in (extra or {}).items():
        if key not in EXTRA_BODY["reserved"]:
            merged[key] = value
    return merged


#: Headers an endpoint's own never set: the app's (contract extra_body.reserved_headers).
RESERVED_HEADERS = frozenset(str(name).lower() for name in EXTRA_BODY["reserved_headers"])


def extra_headers_problem(value: Any) -> str | None:
    """Why ``value`` can't be kept as an endpoint's extra request headers, or None: a JSON object of text values, none
    of them the app's own (contract extra_body.reserved_headers)."""
    if not isinstance(value, dict):
        return "Extra request headers are a JSON object"
    if len(value) > EXTRA_BODY["max_keys"]:
        return f"Extra request headers hold at most {EXTRA_BODY['max_keys']} headers"
    reserved = [name for name in value if str(name).lower() in RESERVED_HEADERS]
    if reserved:
        return f"Extra request headers can't set {', '.join(reserved)}"
    if any(not str(name).strip() or not isinstance(one, str) for name, one in value.items()):
        return "Each extra request header is a name and a text value"
    if len(json.dumps(value, separators=(",", ":"), ensure_ascii=False).encode()) > EXTRA_BODY["max_bytes"]:
        return f"Extra request headers are at most {EXTRA_BODY['max_bytes']} bytes"
    return None


def with_extra_headers(headers: Mapping[str, str], extra: Mapping[str, Any] | None) -> dict[str, str]:
    """The request's headers with the endpoint's own added, never over the app's (Self Hosted AI, 2026-12-07: bifrost
    passes stop_token_ids on only with x-bf-passthrough-extra-params: true)."""
    merged = {
        str(name): str(value) for name, value in (extra or {}).items() if str(name).lower() not in RESERVED_HEADERS
    }
    return {**merged, **headers}
