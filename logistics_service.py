"""HTTP entry point for the shipment-image handoff example."""

import os
from contextlib import asynccontextmanager
from datetime import datetime
from typing import AsyncIterator

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from infrai_handoff import InfraiError, InfraiHandoff
from shipment_story import ShipmentStatus, plan_visual


class ShipmentEvent(BaseModel):
    shipment_id: str = Field(min_length=1, max_length=80)
    status: ShipmentStatus
    occurred_at: datetime
    location: str = Field(min_length=2, max_length=160)
    notes: str = Field(min_length=1, max_length=500)
    link_ttl_seconds: int = Field(default=900, ge=60, le=86400)


class ProofFile(BaseModel):
    shipment_id: str
    artifact_kind: str
    object_key: str
    download_url: str
    expires_seconds: int


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    handoff = InfraiHandoff(bucket=os.environ.get("INFRAI_BUCKET", "shipment-visuals"))
    await handoff.prepare_bucket()
    app.state.handoff = handoff
    yield
    await handoff.close()


app = FastAPI(title="Shipment visual handoff", lifespan=lifespan)


@app.exception_handler(InfraiError)
async def map_infrai_error(_request: Request, exc: InfraiError) -> JSONResponse:
    client_status = exc.status_code if 400 <= exc.status_code < 500 else 502
    return JSONResponse(
        status_code=client_status,
        content={"error": {"code": exc.code, "message": str(exc)}},
    )


@app.post("/shipment-events/render", response_model=ProofFile)
async def render_event(event: ShipmentEvent, request: Request) -> ProofFile:
    plan = plan_visual(
        shipment_id=event.shipment_id,
        status=event.status,
        occurred_at=event.occurred_at,
        location=event.location,
        notes=event.notes,
    )
    hosted = await request.app.state.handoff.publish(plan, event.link_ttl_seconds)
    return ProofFile(
        shipment_id=event.shipment_id,
        artifact_kind=hosted.artifact_kind,
        object_key=hosted.object_key,
        download_url=hosted.download_url,
        expires_seconds=hosted.expires_seconds,
    )
