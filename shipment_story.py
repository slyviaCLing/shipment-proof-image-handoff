"""Domain decisions for turning a shipment event into a useful visual."""

from dataclasses import dataclass
from datetime import datetime
from enum import Enum


class ShipmentStatus(str, Enum):
    DELIVERED = "delivered"
    DAMAGED = "damaged"
    DELAYED = "delayed"


@dataclass(frozen=True)
class VisualPlan:
    artifact_kind: str
    object_key: str
    prompt: str


def plan_visual(
    shipment_id: str,
    status: ShipmentStatus,
    occurred_at: datetime,
    location: str,
    notes: str,
) -> VisualPlan:
    """Make the exception-versus-delivery decision before calling any API."""
    date_path = occurred_at.strftime("%Y/%m/%d")
    safe_shipment_id = "".join(c for c in shipment_id if c.isalnum() or c in "-_")
    if not safe_shipment_id:
        raise ValueError("shipment_id must contain a letter or number")

    if status is ShipmentStatus.DELIVERED:
        artifact_kind = "proof_of_delivery"
        scene = (
            "Create a clear proof-of-delivery image showing an intact sealed parcel "
            f"at {location}. Include a small readable shipment label {shipment_id}."
        )
    else:
        artifact_kind = "shipment_exception"
        scene = (
            f"Create a clear logistics exception record for a {status.value} shipment "
            f"at {location}. Show the parcel and the operational context without people."
        )

    prompt = (
        f"{scene} Event time: {occurred_at.isoformat()}. Operator notes: {notes}. "
        "Documentary warehouse photography, neutral lighting, no brand logos."
    )
    object_key = f"shipments/{safe_shipment_id}/{date_path}/{artifact_kind}.png"
    return VisualPlan(artifact_kind=artifact_kind, object_key=object_key, prompt=prompt)
