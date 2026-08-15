"""Fail-closed MCP transport for the versioned Plane Operation Gateway.

The pinned SDK keeps its normal REST transport for ordinary integrations.  The
MCP server supplies this explicit transport so a public tool either crosses
the shared gateway or returns a stable compatibility disposition.  Route
templates are deliberately enumerated; a guessed resource/category route is
never treated as supported.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import json
from typing import Any
from uuid import uuid4

import requests
from plane.errors.errors import HttpError


SCHEMA_VERSION = "plane.operation/v1"
MAX_PAGE_SIZE = 1000


class GatewayCompatibilityError(HttpError):
    """A stable fail-closed error for an unmapped external SDK call."""

    def __init__(self, code: str, message: str, *, status_code: int = 501) -> None:
        super().__init__(message, status_code, {"code": code, "message": message})
        self.code = code


@dataclass(frozen=True)
class GatewayRoute:
    method: str
    template: str
    operation_id: str
    result_key: str | None
    result_mode: str = "value"
    result_shape: str | None = None
    input_aliases: Mapping[str, str] | None = None
    input_defaults: Mapping[str, Any] | None = None

    def match(self, method: str, endpoint: str) -> dict[str, str] | None:
        expected = self.template.strip("/").split("/")
        actual = endpoint.strip("/").split("/")
        if method.upper() != self.method or len(expected) != len(actual):
            return None
        captures: dict[str, str] = {}
        for expected_part, actual_part in zip(expected, actual):
            if expected_part.startswith("{") and expected_part.endswith("}"):
                captures[expected_part[1:-1]] = actual_part
            elif expected_part != actual_part:
                return None
        return captures


def _route(
    method: str,
    template: str,
    operation_id: str,
    result_key: str | None,
    result_mode: str = "value",
    result_shape: str | None = None,
    input_aliases: Mapping[str, str] | None = None,
    input_defaults: Mapping[str, Any] | None = None,
) -> GatewayRoute:
    return GatewayRoute(
        method,
        template,
        operation_id,
        result_key,
        result_mode,
        result_shape,
        input_aliases,
        input_defaults,
    )


# One exact route family for each generated gateway operation.  Alternate
# official SDK endpoints (lite/archived pages) are listed beside their same
# semantic operation, never inferred by a wildcard.
GATEWAY_ROUTES: tuple[GatewayRoute, ...] = (
    _route("GET", "/users/me", "user.me", "user"),
    _route("GET", "/workspaces/{workspace_slug}/projects/{project_id}/work-items", "work_item.list", "work_items"),
    _route("POST", "/workspaces/{workspace_slug}/projects/{project_id}/work-items", "work_item.create", "work_item"),
    _route("GET", "/workspaces/{workspace_slug}/projects/{project_id}/work-items/{issue_id}", "work_item.retrieve", "work_item"),
    _route("PATCH", "/workspaces/{workspace_slug}/projects/{project_id}/work-items/{issue_id}", "work_item.update", "work_item"),
    _route("DELETE", "/workspaces/{workspace_slug}/projects/{project_id}/work-items/{issue_id}", "work_item.delete", "deleted", "none"),
    _route(
        "POST",
        "/workspaces/{workspace_slug}/projects/{project_id}/work-items/{issue_id}/archive",
        "work_item.archive",
        "work_item",
        "none",
        input_aliases={"issue_id": "work_item_id"},
        input_defaults={"archive": True},
    ),
    _route(
        "DELETE",
        "/workspaces/{workspace_slug}/projects/{project_id}/work-items/{issue_id}/unarchive",
        "work_item.archive",
        "work_item",
        "none",
        input_aliases={"issue_id": "work_item_id"},
        input_defaults={"archive": False},
    ),
    _route("GET", "/workspaces/{workspace_slug}/work-items/search", "work_item.search", "issues"),
    _route("GET", "/workspaces/{workspace_slug}/projects/{project_id}/work-items/{issue_id}/activities", "work_item_activity.list", "activities"),
    _route("GET", "/workspaces/{workspace_slug}/projects/{project_id}/work-items/{issue_id}/activities/{activity_id}", "work_item_activity.retrieve", "activity"),
    _route("GET", "/workspaces/{workspace_slug}/projects/{project_id}/work-items/{issue_id}/relations", "work_item_relation.list", "relations"),
    _route("POST", "/workspaces/{workspace_slug}/projects/{project_id}/work-items/{issue_id}/relations", "work_item_relation.create", "relations"),
    _route(
        "GET",
        "/workspaces/{workspace_slug}/projects/{project_id}/work-items/{issue_id}/dependencies",
        "work_item_relation.list",
        "relations",
        result_shape="dependency_list",
    ),
    _route(
        "GET",
        "/workspaces/{workspace_slug}/projects/{project_id}/work-items/{issue_id}/dependencies/",
        "work_item_relation.list",
        "relations",
        result_shape="dependency_list",
    ),
    _route(
        "POST",
        "/workspaces/{workspace_slug}/projects/{project_id}/work-items/{issue_id}/dependencies",
        "work_item_relation.create",
        "relations",
        result_shape="relation_list",
    ),
    _route(
        "POST",
        "/workspaces/{workspace_slug}/projects/{project_id}/work-items/{issue_id}/dependencies/",
        "work_item_relation.create",
        "relations",
        result_shape="relation_list",
    ),
    _route(
        "GET",
        "/workspaces/{workspace_slug}/projects/{project_id}/work-items/{issue_id}/work-item-relations",
        "work_item_relation.list",
        "relations",
    ),
    _route(
        "GET",
        "/workspaces/{workspace_slug}/projects/{project_id}/work-items/{issue_id}/work-item-relations/",
        "work_item_relation.list",
        "relations",
    ),
    _route(
        "POST",
        "/workspaces/{workspace_slug}/projects/{project_id}/work-items/{issue_id}/work-item-relations",
        "work_item_relation.create",
        "relations",
        result_shape="relation_list",
    ),
    _route(
        "POST",
        "/workspaces/{workspace_slug}/projects/{project_id}/work-items/{issue_id}/work-item-relations/",
        "work_item_relation.create",
        "relations",
        result_shape="relation_list",
    ),
    _route("GET", "/workspaces/{workspace_slug}/projects/{project_id}/cycles", "cycle.list", "cycles"),
    _route("GET", "/workspaces/{workspace_slug}/projects/{project_id}/cycles-lite", "cycle.list", "cycles"),
    _route("GET", "/workspaces/{workspace_slug}/projects/{project_id}/archived-cycles", "cycle.list", "cycles"),
    _route("POST", "/workspaces/{workspace_slug}/projects/{project_id}/cycles", "cycle.create", "cycle"),
    _route("GET", "/workspaces/{workspace_slug}/projects/{project_id}/cycles/{cycle_id}", "cycle.retrieve", "cycle"),
    _route("PATCH", "/workspaces/{workspace_slug}/projects/{project_id}/cycles/{cycle_id}", "cycle.update", "cycle"),
    _route("DELETE", "/workspaces/{workspace_slug}/projects/{project_id}/cycles/{cycle_id}", "cycle.delete", "deleted", "none"),
    _route("GET", "/workspaces/{workspace_slug}/projects/{project_id}/cycles/{cycle_id}/cycle-issues", "cycle.work_item.list", "work_items"),
    _route("POST", "/workspaces/{workspace_slug}/projects/{project_id}/cycles/{cycle_id}/transfer-issues", "cycle.transfer", "message"),
    _route("GET", "/workspaces/{workspace_slug}/projects/{project_id}/modules", "module.list", "modules"),
    _route("GET", "/workspaces/{workspace_slug}/projects/{project_id}/modules-lite", "module.list", "modules"),
    _route("GET", "/workspaces/{workspace_slug}/projects/{project_id}/archived-modules", "module.list", "modules"),
    _route("POST", "/workspaces/{workspace_slug}/projects/{project_id}/modules", "module.create", "module"),
    _route("GET", "/workspaces/{workspace_slug}/projects/{project_id}/modules/{module_id}", "module.retrieve", "module"),
    _route("PATCH", "/workspaces/{workspace_slug}/projects/{project_id}/modules/{module_id}", "module.update", "module"),
    _route("DELETE", "/workspaces/{workspace_slug}/projects/{project_id}/modules/{module_id}", "module.delete", "deleted", "none"),
    _route("GET", "/workspaces/{workspace_slug}/projects/{project_id}/modules/{module_id}/module-issues", "module.work_item.list", "work_items"),
    _route("GET", "/workspaces/{workspace_slug}/projects/{project_id}/intake-issues", "intake.list", "intake_work_items"),
    _route("POST", "/workspaces/{workspace_slug}/projects/{project_id}/intake-issues", "intake.create", "intake_work_item"),
    _route("GET", "/workspaces/{workspace_slug}/projects/{project_id}/intake-issues/{issue_id}", "intake.retrieve", "intake_work_item"),
    _route("PATCH", "/workspaces/{workspace_slug}/projects/{project_id}/intake-issues/{issue_id}", "intake.update", "intake_work_item"),
    _route("DELETE", "/workspaces/{workspace_slug}/projects/{project_id}/intake-issues/{issue_id}", "intake.delete", "deleted", "none"),
    _route("GET", "/workspaces/{workspace_slug}/projects/{project_id}/labels", "label.list", "labels"),
    _route("POST", "/workspaces/{workspace_slug}/projects/{project_id}/labels", "label.create", "label"),
    _route("GET", "/workspaces/{workspace_slug}/projects/{project_id}/labels/{label_id}", "label.retrieve", "label"),
    _route("PATCH", "/workspaces/{workspace_slug}/projects/{project_id}/labels/{label_id}", "label.update", "label"),
    _route("DELETE", "/workspaces/{workspace_slug}/projects/{project_id}/labels/{label_id}", "label.delete", "deleted", "none"),
    _route("GET", "/workspaces/{workspace_slug}/projects", "project.list", "projects"),
    _route("GET", "/workspaces/{workspace_slug}/projects-lite", "project.list", "projects"),
    _route("POST", "/workspaces/{workspace_slug}/projects", "project.create", "project"),
    _route("GET", "/workspaces/{workspace_slug}/projects/{project_id}", "project.retrieve", "project"),
    _route("PATCH", "/workspaces/{workspace_slug}/projects/{project_id}", "project.update", "project"),
    _route("DELETE", "/workspaces/{workspace_slug}/projects/{project_id}", "project.delete", "deleted", "none"),
    _route("GET", "/workspaces/{workspace_slug}/projects/{project_id}/states", "state.list", "states"),
    _route("POST", "/workspaces/{workspace_slug}/projects/{project_id}/states", "state.create", "state"),
    _route("GET", "/workspaces/{workspace_slug}/projects/{project_id}/states/{state_id}", "state.retrieve", "state"),
    _route("PATCH", "/workspaces/{workspace_slug}/projects/{project_id}/states/{state_id}", "state.update", "state"),
    _route("DELETE", "/workspaces/{workspace_slug}/projects/{project_id}/states/{state_id}", "state.delete", "deleted", "none"),
    _route("GET", "/workspaces/{workspace_slug}/projects/{project_id}/work-items/{issue_id}/comments", "comment.list", "comments"),
    _route("GET", "/workspaces/{workspace_slug}/projects/{project_id}/work-items/{issue_id}/comments/{comment_id}", "comment.retrieve", "comment"),
    _route("POST", "/workspaces/{workspace_slug}/projects/{project_id}/work-items/{issue_id}/comments", "comment.create", "comment"),
    _route("PATCH", "/workspaces/{workspace_slug}/projects/{project_id}/work-items/{issue_id}/comments/{comment_id}", "comment.update", "comment"),
    _route("DELETE", "/workspaces/{workspace_slug}/projects/{project_id}/work-items/{issue_id}/comments/{comment_id}", "comment.delete", "deleted", "none"),
    _route("GET", "/workspaces/{workspace_slug}/projects/{project_id}/work-items/{issue_id}/links", "link.list", "links"),
    _route("GET", "/workspaces/{workspace_slug}/projects/{project_id}/work-items/{issue_id}/links/{link_id}", "link.retrieve", "link"),
    _route("POST", "/workspaces/{workspace_slug}/projects/{project_id}/work-items/{issue_id}/links", "link.create", "link"),
    _route("PATCH", "/workspaces/{workspace_slug}/projects/{project_id}/work-items/{issue_id}/links/{link_id}", "link.update", "link"),
    _route("DELETE", "/workspaces/{workspace_slug}/projects/{project_id}/work-items/{issue_id}/links/{link_id}", "link.delete", "deleted", "none"),
    _route("GET", "/workspaces/{workspace_slug}/projects/{project_id}/pages", "page.list", "pages"),
    _route("GET", "/workspaces/{workspace_slug}/pages", "page.list", "pages"),
    _route("GET", "/workspaces/{workspace_slug}/projects/{project_id}/pages/{page_id}", "page.retrieve", "page"),
    _route("GET", "/workspaces/{workspace_slug}/pages/{page_id}", "page.retrieve", "page"),
    _route("POST", "/workspaces/{workspace_slug}/projects/{project_id}/pages", "page.create", "page"),
    _route("POST", "/workspaces/{workspace_slug}/pages", "page.create", "page"),
    _route("GET", "/workspaces/{workspace_slug}/projects/{project_id}/project-members", "project_member.list", "members"),
    _route("GET", "/workspaces/{workspace_slug}/projects/{project_id}/project-members-lite", "project_member.list", "members"),
    _route("GET", "/workspaces/{workspace_slug}/members", "workspace_member.list", "members"),
    _route("GET", "/workspaces/{workspace_slug}/members-lite", "workspace_member.list", "members"),
    _route("GET", "/workspaces/{workspace_slug}/projects/{project_id}/work-items/{issue_id}/attachments", "work_item_attachment.list", "attachments"),
    _route("DELETE", "/workspaces/{workspace_slug}/projects/{project_id}/work-items/{issue_id}/attachments/{attachment_id}", "work_item_attachment.delete", "deleted", "none"),
)


SPECIAL_OPERATION_IDS = frozenset(
    {
        "work_item_attachment.download_url",
        "work_item_attachment.upload_from_url",
        "work_item_attachment.read",
    }
)
SUPPORTED_OPERATION_IDS = frozenset(route.operation_id for route in GATEWAY_ROUTES) | SPECIAL_OPERATION_IDS
if len(SUPPORTED_OPERATION_IDS) != 65:
    raise RuntimeError("The MCP gateway route table must cover exactly 65 registered operations")


def _json_payload(response: requests.Response) -> Mapping[str, Any]:
    try:
        payload = response.json()
    except ValueError:
        payload = response.text
    if not isinstance(payload, Mapping):
        raise HttpError("Plane gateway returned a non-object response", response.status_code, payload)
    return payload


class PlaneGatewayTransport:
    """SDK transport that posts one caller-bound request to the gateway."""

    def __init__(
        self,
        *,
        base_url: str,
        workspace_slug: str,
        api_key: str | None = None,
        access_token: str | None = None,
        session: requests.Session | None = None,
        call_id: str | None = None,
    ) -> None:
        if not workspace_slug:
            raise GatewayCompatibilityError(
                "MCP_WORKSPACE_CONTEXT_REQUIRED",
                "The authenticated MCP context did not provide a workspace.",
                status_code=400,
            )
        if bool(api_key) == bool(access_token):
            raise GatewayCompatibilityError(
                "MCP_AUTH_CONTEXT_INVALID",
                "Exactly one API-key or OAuth bearer credential is required.",
                status_code=401,
            )
        self.workspace_slug = workspace_slug
        self.gateway_url = f"{base_url.rstrip('/')}/api/v1/operations/"
        self.api_key = api_key
        self.access_token = access_token
        self.session = session or requests.Session()
        self.call_id = call_id or uuid4().hex
        self._request_number = 0

    def _find_route(self, method: str, endpoint: str) -> tuple[GatewayRoute, dict[str, str]]:
        for route in GATEWAY_ROUTES:
            captures = route.match(method, endpoint)
            if captures is not None:
                if captures.get("workspace_slug") != self.workspace_slug:
                    raise GatewayCompatibilityError(
                        "MCP_WORKSPACE_SUBSTITUTION_REJECTED",
                        "The SDK endpoint workspace does not match the authenticated MCP workspace.",
                        status_code=400,
                    )
                return route, captures
        raise GatewayCompatibilityError(
            "MCP_ACTION_GATEWAY_MAPPING_UNAVAILABLE",
            "This pinned MCP action has no exact gateway transport mapping.",
        )

    @staticmethod
    def _input(
        captures: Mapping[str, str],
        data: Any,
        params: Mapping[str, Any] | None,
        *,
        aliases: Mapping[str, str] | None = None,
        defaults: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {}
        for key, value in captures.items():
            if key != "workspace_slug":
                payload[(aliases or {}).get(key, key)] = value
        if defaults:
            payload.update(defaults)
        if isinstance(data, Mapping):
            if {"caller", "workspace_slug", "_caller_id"} & set(data):
                raise GatewayCompatibilityError(
                    "MCP_CALLER_SUBSTITUTION_REJECTED",
                    "Caller and workspace identity are bound by the authenticated MCP context.",
                    status_code=400,
                )
            payload.update(data)
        elif data is not None:
            raise GatewayCompatibilityError("MCP_ARGUMENTS_INVALID", "SDK request data must be an object.", status_code=400)
        if params:
            payload["params"] = dict(params)
        if "search" in payload and "query" not in payload:
            payload["query"] = payload.pop("search")
        nested_params = payload.get("params")
        if isinstance(nested_params, dict) and "search" in nested_params and "query" not in payload:
            payload["query"] = nested_params.pop("search")
            if not nested_params:
                payload.pop("params")
        if "issues" in payload and "work_item_ids" not in payload:
            payload["work_item_ids"] = payload.pop("issues")
        if "relation_definition_type" in payload and "relation_definition_label" not in payload:
            payload["relation_definition_label"] = payload.pop("relation_definition_type")
        return payload

    @staticmethod
    def _validate_receipt(payload: Mapping[str, Any], operation_id: str) -> None:
        caller = payload.get("caller")
        idempotency = payload.get("idempotency")
        if (
            payload.get("schema_version") != SCHEMA_VERSION
            or payload.get("operation_id") != operation_id
            or not isinstance(caller, Mapping)
            or caller.get("type") != "user"
            or not caller.get("id")
            or not isinstance(payload.get("audit_receipt"), str)
            or not isinstance(idempotency, Mapping)
            or not isinstance(idempotency.get("replayed"), bool)
        ):
            raise GatewayCompatibilityError(
                "MCP_GATEWAY_RECEIPT_INVALID",
                "Plane gateway returned an incomplete caller, audit, or replay receipt.",
                status_code=502,
            )

    def request(
        self,
        method: str,
        endpoint: str,
        *,
        data: Mapping[str, Any] | list[Any] | None = None,
        params: Mapping[str, Any] | None = None,
    ) -> Any:
        route, captures = self._find_route(method, endpoint)
        self._request_number += 1
        input_payload = self._input(
            captures,
            data,
            params,
            aliases=route.input_aliases,
            defaults=route.input_defaults,
        )
        envelope = {
            "schema_version": SCHEMA_VERSION,
            "operation_id": route.operation_id,
            "workspace_slug": self.workspace_slug,
            "idempotency_key": f"mcp:{self.call_id}:{self._request_number}",
            "correlation_id": f"mcp:{self.call_id}",
            "input": input_payload,
        }
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["X-Api-Key"] = self.api_key
        elif self.access_token:
            headers["Authorization"] = f"Bearer {self.access_token}"
        try:
            response = self.session.post(self.gateway_url, headers=headers, json=envelope, timeout=30)
        except requests.RequestException as exc:
            raise HttpError("Plane gateway request failed", 503, {"code": "UPSTREAM_FAILURE"}) from exc
        payload = _json_payload(response)
        self._validate_receipt(payload, route.operation_id)
        if not payload.get("ok"):
            error = payload.get("error")
            if not isinstance(error, Mapping):
                raise GatewayCompatibilityError("INTERNAL_ERROR", "Plane gateway returned an invalid error envelope.", status_code=502)
            raise HttpError(str(error.get("message", "The operation could not be completed.")), response.status_code, dict(error))
        if route.result_mode == "none":
            return None
        result = payload.get("result")
        if not isinstance(result, Mapping) or route.result_key is None or route.result_key not in result:
            raise GatewayCompatibilityError(
                "MCP_GATEWAY_RESULT_INVALID",
                "Plane gateway returned a result outside the SDK compatibility contract.",
                status_code=502,
            )
        value = result[route.result_key]
        if route.result_shape == "relation_list" and isinstance(value, Mapping):
            value = value.get("relations", [])
        elif route.result_shape == "dependency_list" and isinstance(value, Mapping):
            value = {
                key: [
                    item.get("issue_id", item) if isinstance(item, Mapping) else item
                    for item in items
                ]
                for key, items in value.items()
            }
        encoded = json.dumps(value, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        if len(encoded) > 16 * 1024:
            raise GatewayCompatibilityError("MCP_GATEWAY_RESULT_TOO_LARGE", "The gateway result exceeds the bounded MCP response contract.")
        if isinstance(value, Mapping) and "results" in value and isinstance(value["results"], list):
            requested = input_payload.get("per_page")
            if requested is not None and (isinstance(requested, bool) or not isinstance(requested, int) or not 1 <= requested <= MAX_PAGE_SIZE):
                raise GatewayCompatibilityError("MCP_PAGE_BOUNDS_INVALID", "The public page size must be between 1 and 1000.", status_code=400)
            if requested is not None and len(value["results"]) > requested:
                raise GatewayCompatibilityError("MCP_PAGE_BOUNDS_INVALID", "The gateway returned more items than requested.", status_code=502)
        return value

    def request_special(self, action: str, endpoint: str, *, data: Mapping[str, Any] | None = None) -> Any:
        """Execute an attachment action whose public SDK method is not REST-shaped."""

        detail_route = GatewayRoute(
            "GET",
            "/workspaces/{workspace_slug}/projects/{project_id}/work-items/{issue_id}/attachments/{attachment_id}",
            "work_item_attachment.download_url",
            "attachment",
        )
        captures = detail_route.match("GET", endpoint)
        if captures is None or captures.get("workspace_slug") != self.workspace_slug:
            raise GatewayCompatibilityError(
                "MCP_WORKSPACE_SUBSTITUTION_REJECTED",
                "The attachment endpoint does not match the authenticated MCP workspace.",
                status_code=400,
            )
        if action == "attachment_download_url":
            operation_id, result_key = "work_item_attachment.download_url", "attachment"
        elif action == "attachment_read":
            operation_id, result_key = "work_item_attachment.read", "attachment_read"
        else:
            raise GatewayCompatibilityError("MCP_ACTION_GATEWAY_MAPPING_UNAVAILABLE", "The SDK special action has no exact gateway mapping.")
        self._request_number += 1
        envelope = {
            "schema_version": SCHEMA_VERSION,
            "operation_id": operation_id,
            "workspace_slug": self.workspace_slug,
            "idempotency_key": f"mcp:{self.call_id}:{self._request_number}",
            "correlation_id": f"mcp:{self.call_id}",
            "input": self._input(captures, data, None),
        }
        headers = {"Content-Type": "application/json"}
        headers["X-Api-Key" if self.api_key else "Authorization"] = self.api_key or f"Bearer {self.access_token}"
        try:
            response = self.session.post(self.gateway_url, headers=headers, json=envelope, timeout=30)
        except requests.RequestException as exc:
            raise HttpError("Plane gateway request failed", 503, {"code": "UPSTREAM_FAILURE"}) from exc
        payload = _json_payload(response)
        self._validate_receipt(payload, operation_id)
        if not payload.get("ok"):
            error = payload.get("error")
            raise HttpError(str(error.get("message", "The operation could not be completed.")), response.status_code, dict(error or {}))
        result = payload.get("result")
        if not isinstance(result, Mapping) or result_key not in result:
            raise GatewayCompatibilityError("MCP_GATEWAY_RESULT_INVALID", "The attachment gateway result is invalid.", status_code=502)
        value = result[result_key]
        if action == "attachment_download_url" and isinstance(value, Mapping):
            return value.get("download_url")
        return value

    def upload_from_url(self, *, project_id: str, issue_id: str, url: str, name: str | None) -> Any:
        """Use the gateway-owned bounded public URL attachment operation."""

        self._request_number += 1
        envelope = {
            "schema_version": SCHEMA_VERSION,
            "operation_id": "work_item_attachment.upload_from_url",
            "workspace_slug": self.workspace_slug,
            "idempotency_key": f"mcp:{self.call_id}:{self._request_number}",
            "correlation_id": f"mcp:{self.call_id}",
            "input": {"project_id": project_id, "issue_id": issue_id, "url": url, "name": name},
        }
        headers = {"Content-Type": "application/json"}
        headers["X-Api-Key" if self.api_key else "Authorization"] = self.api_key or f"Bearer {self.access_token}"
        try:
            response = self.session.post(self.gateway_url, headers=headers, json=envelope, timeout=30)
        except requests.RequestException as exc:
            raise HttpError("Plane gateway request failed", 503, {"code": "UPSTREAM_FAILURE"}) from exc
        payload = _json_payload(response)
        self._validate_receipt(payload, "work_item_attachment.upload_from_url")
        if not payload.get("ok"):
            error = payload.get("error")
            raise HttpError(str(error.get("message", "The operation could not be completed.")), response.status_code, dict(error or {}))
        result = payload.get("result")
        if not isinstance(result, Mapping) or "attachment" not in result:
            raise GatewayCompatibilityError("MCP_GATEWAY_RESULT_INVALID", "The attachment gateway result is invalid.", status_code=502)
        return result["attachment"]
