"""Pure protocol proofs for the external MCP gateway transport."""

from typing import Any

import pytest
from plane.errors.errors import HttpError

from plane_mcp.gateway import (
    GATEWAY_ROUTES,
    GatewayCompatibilityError,
    PlaneGatewayTransport,
)


class FakeResponse:
    text = ""

    def __init__(self, payload: dict[str, Any], status_code: int = 200) -> None:
        self.payload = payload
        self.status_code = status_code

    def json(self) -> dict[str, Any]:
        return self.payload


class FakeSession:
    def __init__(self, payload: dict[str, Any], status_code: int = 200) -> None:
        self.payload = payload
        self.status_code = status_code
        self.calls: list[tuple[str, dict[str, Any], dict[str, str]]] = []

    def post(self, url: str, *, headers: dict[str, str], json: dict[str, Any], timeout: int) -> FakeResponse:
        self.calls.append((url, json, headers))
        return FakeResponse(self.payload, self.status_code)


def envelope(operation_id: str, result: dict[str, Any], *, replayed: bool = False) -> dict[str, Any]:
    return {
        "schema_version": "plane.operation/v1",
        "operation_id": operation_id,
        "ok": True,
        "result": result,
        "caller": {"type": "user", "id": "u1"},
        "audit_receipt": "a1",
        "idempotency": {"replayed": replayed},
    }


def failure_envelope(operation_id: str, code: str, message: str) -> dict[str, Any]:
    return {
        "schema_version": "plane.operation/v1",
        "operation_id": operation_id,
        "ok": False,
        "error": {"code": code, "message": message},
        "caller": {"type": "user", "id": "u1"},
        "audit_receipt": "a1",
        "idempotency": {"replayed": False},
    }


def test_route_table_is_explicit_and_covers_the_registered_operations() -> None:
    assert all("*" not in route.template for route in GATEWAY_ROUTES)


@pytest.mark.parametrize(
    ("method", "action", "data"),
    [("POST", "archive", {}), ("DELETE", "unarchive", None)],
)
def test_work_item_archive_routes_share_the_canonical_operation(
    method: str, action: str, data: dict[str, Any] | None
) -> None:
    session = FakeSession(envelope("work_item.archive", {"work_item": {"id": "i1"}}))
    transport = PlaneGatewayTransport(
        base_url="https://plane.example",
        workspace_slug="acme",
        api_key="key",
        session=session,
        call_id="call-1",
    )

    result = transport.request(
        method,
        f"/workspaces/acme/projects/p1/work-items/i1/{action}",
        data=data,
    )

    assert result is None
    _, request, headers = session.calls[0]
    assert headers["X-Api-Key"] == "key"
    assert request == {
        "schema_version": "plane.operation/v1",
        "operation_id": "work_item.archive",
        "workspace_slug": "acme",
        "idempotency_key": "mcp:call-1:1",
        "correlation_id": "mcp:call-1",
        "input": {
            "project_id": "p1",
            "work_item_id": "i1",
            "archive": action == "archive",
        },
    }


def test_attachment_operations_share_gateway_executor() -> None:
    session = FakeSession(
        envelope("work_item_attachment.download_url", {"attachment": {"download_url": "https://files.example/a"}})
    )
    transport = PlaneGatewayTransport(
        base_url="https://plane.example",
        workspace_slug="acme",
        api_key="key",
        session=session,
        call_id="call-1",
    )

    assert (
        transport.request_special(
            "attachment_download_url",
            "/workspaces/acme/projects/p1/work-items/i1/attachments/a1",
            data={"name": "a.txt"},
        )
        == "https://files.example/a"
    )
    _, request, _ = session.calls[0]
    assert request["operation_id"] == "work_item_attachment.download_url"
    assert request["idempotency_key"] == "mcp:call-1:1"
    assert request["input"] == {"project_id": "p1", "issue_id": "i1", "attachment_id": "a1", "name": "a.txt"}

    session.payload = envelope("work_item_attachment.upload_from_url", {"attachment": {"id": "a2"}})
    assert transport.upload_from_url(project_id="p1", issue_id="i1", url="https://files.example/b", name="b.txt") == {
        "id": "a2"
    }
    _, request, _ = session.calls[1]
    assert request["operation_id"] == "work_item_attachment.upload_from_url"
    assert request["idempotency_key"] == "mcp:call-1:2"


def test_transport_posts_gateway_envelope_with_auth_bound_workspace() -> None:
    session = FakeSession(envelope("work_item.retrieve", {"work_item": {"id": "i1"}}))
    transport = PlaneGatewayTransport(
        base_url="https://plane.example",
        workspace_slug="acme",
        access_token="oauth-token",
        session=session,
        call_id="call-1",
    )

    result = transport.request(
        "GET",
        "/workspaces/acme/projects/p1/work-items/i1",
        params={"fields": "id,name"},
    )

    assert result == {"id": "i1"}
    _, request, headers = session.calls[0]
    assert headers["Authorization"] == "Bearer oauth-token"
    assert request["workspace_slug"] == "acme"
    assert request["input"] == {"project_id": "p1", "issue_id": "i1", "params": {"fields": "id,name"}}
    assert "caller" not in request["input"]


def test_transport_normalizes_nested_search_without_changing_adjacent_params() -> None:
    session = FakeSession(envelope("work_item.search", {"issues": []}))
    transport = PlaneGatewayTransport(
        base_url="https://plane.example",
        workspace_slug="acme",
        api_key="key",
        session=session,
        call_id="call-1",
    )

    result = transport.request(
        "GET",
        "/workspaces/acme/work-items/search",
        params={
            "search": "Gateway",
            "expand": "project",
            "fields": "id,name",
            "external_id": "external-1",
            "external_source": "crm",
            "order_by": "-updated_at",
            "per_page": 20,
            "cursor": "cursor:1",
        },
    )

    assert result == []
    _, request, _ = session.calls[0]
    assert request["input"] == {
        "query": "Gateway",
        "params": {
            "expand": "project",
            "fields": "id,name",
            "external_id": "external-1",
            "external_source": "crm",
            "order_by": "-updated_at",
            "per_page": 20,
            "cursor": "cursor:1",
        },
    }


def test_transport_does_not_mutate_nested_search_input() -> None:
    session = FakeSession(envelope("work_item.search", {"issues": []}))
    transport = PlaneGatewayTransport(
        base_url="https://plane.example",
        workspace_slug="acme",
        api_key="key",
        session=session,
    )
    data = {"params": {"search": "Gateway", "fields": "id"}}

    transport.request("GET", "/workspaces/acme/work-items/search", data=data)

    assert data == {"params": {"search": "Gateway", "fields": "id"}}


def test_transport_keeps_existing_top_level_search_compatibility() -> None:
    session = FakeSession(envelope("work_item.search", {"issues": []}))
    transport = PlaneGatewayTransport(
        base_url="https://plane.example",
        workspace_slug="acme",
        api_key="key",
        session=session,
    )

    assert transport.request("GET", "/workspaces/acme/work-items/search", data={"search": "Gateway"}) == []
    _, request, _ = session.calls[0]
    assert request["input"] == {"query": "Gateway"}


def test_transport_preserves_empty_nested_search_as_an_empty_query() -> None:
    session = FakeSession(envelope("work_item.search", {"issues": []}))
    transport = PlaneGatewayTransport(
        base_url="https://plane.example",
        workspace_slug="acme",
        api_key="key",
        session=session,
    )

    assert transport.request("GET", "/workspaces/acme/work-items/search", params={"search": ""}) == []
    _, request, _ = session.calls[0]
    assert request["input"] == {"query": ""}


def test_transport_preserves_gateway_error_for_invalid_nested_search() -> None:
    session = FakeSession(failure_envelope("work_item.search", "VALIDATION_ERROR", "Invalid query"), status_code=400)
    transport = PlaneGatewayTransport(
        base_url="https://plane.example",
        workspace_slug="acme",
        api_key="key",
        session=session,
    )

    with pytest.raises(HttpError) as invalid:
        transport.request("GET", "/workspaces/acme/work-items/search", params={"search": None})

    assert invalid.value.status_code == 400
    assert invalid.value.response == {"code": "VALIDATION_ERROR", "message": "Invalid query"}
    _, request, _ = session.calls[0]
    assert request["input"] == {"query": None}


def test_transport_normalizes_search_on_a_replayed_receipt_with_stable_metadata() -> None:
    session = FakeSession(envelope("work_item.search", {"issues": []}, replayed=True))
    transport = PlaneGatewayTransport(
        base_url="https://plane.example",
        workspace_slug="acme",
        access_token="oauth-token",
        session=session,
        call_id="call-1",
    )

    assert transport.request("GET", "/workspaces/acme/work-items/search", params={"search": "Gateway"}) == []
    _, request, headers = session.calls[0]
    assert request["input"] == {"query": "Gateway"}
    assert request["idempotency_key"] == "mcp:call-1:1"
    assert request["correlation_id"] == "mcp:call-1"
    assert headers["Authorization"] == "Bearer oauth-token"


def test_transport_rejects_workspace_substitution_and_unmapped_actions() -> None:
    session = FakeSession(envelope("user.me", {"user": {"id": "u1"}}))
    transport = PlaneGatewayTransport(
        base_url="https://plane.example",
        workspace_slug="acme",
        api_key="key",
        session=session,
    )

    with pytest.raises(GatewayCompatibilityError) as substituted:
        transport.request("GET", "/workspaces/other/projects/p1/states")
    assert getattr(substituted.value, "code", None) == "MCP_WORKSPACE_SUBSTITUTION_REJECTED"

    with pytest.raises(GatewayCompatibilityError) as deferred:
        transport.request("GET", "/workspaces/acme/customers")
    assert getattr(deferred.value, "code", None) == "MCP_ACTION_GATEWAY_MAPPING_UNAVAILABLE"
    assert session.calls == []


def test_transport_accepts_replayed_receipt_with_stable_request_metadata() -> None:
    session = FakeSession(envelope("work_item.update", {"work_item": {"id": "i1"}}, replayed=True))
    transport = PlaneGatewayTransport(
        base_url="https://plane.example",
        workspace_slug="acme",
        access_token="oauth-token",
        session=session,
        call_id="call-1",
    )

    result = transport.request(
        "PATCH",
        "/workspaces/acme/projects/p1/work-items/i1",
        data={"name": "Renamed"},
    )

    assert result == {"id": "i1"}
    _, request, headers = session.calls[0]
    assert request["idempotency_key"] == "mcp:call-1:1"
    assert request["correlation_id"] == "mcp:call-1"
    assert headers["Authorization"] == "Bearer oauth-token"


def test_transport_maps_gateway_denial_to_the_sdk_error_contract() -> None:
    session = FakeSession(failure_envelope("work_item.archive", "NOT_AUTHORIZED", "Denied"), status_code=403)
    transport = PlaneGatewayTransport(
        base_url="https://plane.example",
        workspace_slug="acme",
        api_key="key",
        session=session,
    )

    with pytest.raises(HttpError) as denied:
        transport.request(
            "POST",
            "/workspaces/acme/projects/p1/work-items/i1/archive",
            data={},
        )

    assert denied.value.status_code == 403
    assert denied.value.response == {"code": "NOT_AUTHORIZED", "message": "Denied"}
    assert len(session.calls) == 1
