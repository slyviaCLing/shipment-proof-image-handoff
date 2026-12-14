from datetime import datetime, timezone

from shipment_story import ShipmentStatus, plan_visual


def test_damaged_event_becomes_exception_artifact() -> None:
    plan = plan_visual(
        shipment_id="CN-8042",
        status=ShipmentStatus.DAMAGED,
        occurred_at=datetime(2026, 9, 14, 8, 30, tzinfo=timezone.utc),
        location="Shanghai sorting bay 4",
        notes="Outer carton is crushed on the left edge",
    )

    assert plan.artifact_kind == "shipment_exception"
    assert plan.object_key == (
        "shipments/CN-8042/2026/09/14/shipment_exception.png"
    )
    assert "damaged shipment" in plan.prompt
    assert "Outer carton is crushed" in plan.prompt
