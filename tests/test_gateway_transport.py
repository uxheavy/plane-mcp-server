"""Pure protocol proofs for the external MCP gateway transport."""

from typing import Any

import pytest

from plane_mcp.gateway import GATEWAY_ROUTES, SPECIAL_OPERATION_IDS, PlaneGatewayTransport


class FakeResponse:
    status_code = 200
    text = ""

    def __init__(self, payload: dict[str, Any]) -> None:
        self.payload = payload

    def json(self) -> dict[str, Any]:
        return self.payload


class FakeSession:
    def __init__(self, payload: dict[str, Any]) -> None:
        self.payload = payload
        self.calls: list[tuple[str, dict[str, Any], dict[str, str]]] = []

    def post(self, url: str, *, headers: dict[str, str], json: dict[str, Any], timeout: int) -> FakeResponse:
        self.calls.append((url, json, headers))
        return FakeResponse(self.payload)


def envelope(operation_id: str, result: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": "plane.operation/v1",
        "operation_id": operation_id,
        "ok": True,
        "result": result,
        "caller": {"type": "user", "id": "u1"},
        "audit_receipt": "a1",
        "idempotency": {"replayed": False},
    }


def test_route_table_is_explicit_and_covers_the_registered_operations() -> None:
    assert len({route.operation_id for route in GATEWAY_ROUTES} | SPECIAL_OPERATION_IDS) == 64
    assert all("*" not in route.template for route in GATEWAY_ROUTES)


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


def test_transport_rejects_workspace_substitution_and_unmapped_actions() -> None:
    session = FakeSession(envelope("user.me", {"user": {"id": "u1"}}))
    transport = PlaneGatewayTransport(
        base_url="https://plane.example",
        workspace_slug="acme",
        api_key="key",
        session=session,
    )

    with pytest.raises(Exception) as substituted:
        transport.request("GET", "/workspaces/other/projects/p1/states")
    assert getattr(substituted.value, "code", None) == "MCP_WORKSPACE_SUBSTITUTION_REJECTED"

    with pytest.raises(Exception) as deferred:
        transport.request("GET", "/workspaces/acme/customers")
    assert getattr(deferred.value, "code", None) == "MCP_ACTION_GATEWAY_MAPPING_UNAVAILABLE"
