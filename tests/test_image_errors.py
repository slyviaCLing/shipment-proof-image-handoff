from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import pytest
from fastapi.testclient import TestClient
from openai import APIConnectionError, APIStatusError

from infrai_handoff import InfraiHandoff
from logistics_service import app


@pytest.mark.parametrize("status", [400, 401, 403, 422, 429, 503])
@pytest.mark.parametrize("nested", [False, True])
def test_image_rejection_keeps_controlled_http_status(status, nested):
    request = httpx.Request("POST", "https://api.infrai.cc/v1/images/generations")
    detail = {"code": "TEST_REJECTION", "message": "Image request rejected"}
    error = APIStatusError(
        "Image request rejected",
        response=httpx.Response(status, request=request),
        body={"error": detail} if nested else detail,
    )
    handoff = InfraiHandoff.__new__(InfraiHandoff)
    handoff.ai = SimpleNamespace(images=SimpleNamespace(generate=Mock(side_effect=error)))
    app.state.handoff = handoff
    response = TestClient(app).post("/shipment-events/render", json={
        "shipment_id": "test", "status": "damaged",
        "occurred_at": "2026-09-14T08:30:00Z", "location": "Test warehouse",
        "notes": "Damaged carton",
    })
    assert response.status_code == (status if status < 500 else 502)
    assert response.json() == {"error": detail}


def test_image_connection_error_is_controlled():
    error = APIConnectionError(request=httpx.Request("POST", "https://api.infrai.cc/v1/images/generations"))
    handoff = InfraiHandoff.__new__(InfraiHandoff)
    handoff.ai = SimpleNamespace(images=SimpleNamespace(generate=Mock(side_effect=error)))
    app.state.handoff = handoff
    response = TestClient(app).post("/shipment-events/render", json={
        "shipment_id": "test", "status": "damaged",
        "occurred_at": "2026-09-14T08:30:00Z", "location": "Test warehouse",
        "notes": "Damaged carton",
    })
    assert response.status_code == 502
    assert response.json()["error"]["code"] == "IMAGE_GENERATION_UNAVAILABLE"
