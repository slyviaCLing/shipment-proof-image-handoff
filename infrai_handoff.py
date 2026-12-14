"""Generate a shipment visual, store it, and issue its private download URL."""

import asyncio
import base64
import os
from dataclasses import dataclass
from email.utils import parsedate_to_datetime
from typing import Any

import httpx
from openai import APIConnectionError, APIStatusError, OpenAI

from shipment_story import VisualPlan


BASE_URL = "https://api.infrai.cc/v1"


class InfraiError(Exception):
    def __init__(self, code: str, detail: dict[str, Any], status_code: int) -> None:
        super().__init__(detail.get("message", code))
        self.code = code
        self.detail = detail
        self.status_code = status_code


@dataclass(frozen=True)
class HostedVisual:
    artifact_kind: str
    object_key: str
    download_url: str
    expires_seconds: int


class InfraiHandoff:
    """One credential and API origin for both the AI and storage operations."""

    def __init__(self, bucket: str) -> None:
        self.api_key = os.environ["INFRAI_API_KEY"]
        self.bucket = bucket
        self.ai = OpenAI(
            api_key=self.api_key,
            base_url="https://api.infrai.cc/v1",
            max_retries=3,
        )
        self.http = httpx.AsyncClient(
            headers={"Authorization": f"Bearer {self.api_key}"}
        )

    async def close(self) -> None:
        await self.http.aclose()

    async def prepare_bucket(self) -> None:
        await self._request(
            method="POST",
            path="/storage/bucket/create",
            body={"name": self.bucket},
            idempotency_key=f"bucket-{self.bucket}",
        )

    async def publish(self, plan: VisualPlan, expires_seconds: int) -> HostedVisual:
        try:
            generation = await asyncio.to_thread(
                self.ai.images.generate,
                model="auto",
                prompt=plan.prompt,
                response_format="b64_json",
                extra_headers={"Idempotency-Key": f"image-{plan.object_key}"},
            )
        except APIStatusError as exc:
            detail = exc.body if isinstance(exc.body, dict) else {}
            if isinstance(detail.get("error"), dict):
                detail = detail["error"]
            detail = {**detail, "message": detail.get("message") or str(exc)}
            raise InfraiError(
                str(detail.get("code") or "IMAGE_GENERATION_FAILED"),
                detail,
                exc.status_code,
            ) from exc
        except APIConnectionError as exc:
            raise InfraiError(
                "IMAGE_GENERATION_UNAVAILABLE", {"message": str(exc)}, 502
            ) from exc
        encoded = generation.data[0].b64_json
        if encoded is None:
            raise ValueError("image response did not contain base64 data")
        base64.b64decode(encoded, validate=True)

        await self._request(
            method="PUT",
            path=f"/storage/object/put/{self.bucket}/{plan.object_key}",
            body={
                "data_base64": encoded,
                "content_type": "image/png",
                "idempotency_key": f"put-{plan.object_key}",
            },
            idempotency_key=f"put-{plan.object_key}",
        )
        signed = await self._request(
            method="POST",
            path=f"/storage/object/presign/{self.bucket}/{plan.object_key}",
            body={
                "op": "get",
                "expires_seconds": expires_seconds,
                "response_disposition": "inline",
                "idempotency_key": f"get-{plan.object_key}-{expires_seconds}",
            },
            idempotency_key=f"get-{plan.object_key}-{expires_seconds}",
        )
        return HostedVisual(
            artifact_kind=plan.artifact_kind,
            object_key=plan.object_key,
            download_url=signed["url"],
            expires_seconds=expires_seconds,
        )

    async def _request(
        self,
        method: str,
        path: str,
        body: dict[str, Any],
        idempotency_key: str,
    ) -> dict[str, Any]:
        headers = {"Idempotency-Key": idempotency_key}
        for attempt in range(4):
            response = await self.http.request(
                method=method,
                url=f"{BASE_URL}{path}",
                json=body,
                headers=headers,
            )
            try:
                envelope = response.json()
            except ValueError:
                response.raise_for_status()
                raise ValueError("Infrai response was not a JSON envelope")

            if response.status_code == 429 and attempt < 3:
                await asyncio.sleep(self._retry_delay(response, attempt))
                continue
            if not envelope.get("ok"):
                error = envelope.get("error") or {"message": "Request rejected"}
                raise InfraiError(
                    str(error.get("code", "REQUEST_REJECTED")),
                    error,
                    response.status_code,
                )
            if response.status_code >= 500:
                response.raise_for_status()
            return envelope.get("data") or {}
        raise RuntimeError("retry sequence ended unexpectedly")

    @staticmethod
    def _retry_delay(response: httpx.Response, attempt: int) -> float:
        value = response.headers.get("Retry-After")
        if value:
            try:
                return max(0.0, float(value))
            except ValueError:
                try:
                    retry_at = parsedate_to_datetime(value)
                    return max(0.0, (retry_at - parsedate_to_datetime(response.headers["Date"])).total_seconds())
                except (KeyError, TypeError, ValueError):
                    pass
        return float(2**attempt)
