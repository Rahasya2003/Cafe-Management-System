from __future__ import annotations

import json
from abc import ABC, abstractmethod
from typing import Any

import boto3

from app.core.config import get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)


class EventPublisher(ABC):
    """Publishes post-commit domain events to realtime clients."""

    @abstractmethod
    def publish(self, channels: list[str], event_type: str, payload: dict[str, Any]) -> None:
        raise NotImplementedError


class PollingEventPublisher(EventPublisher):
    """No-op publisher used in polling mode; clients refetch REST state."""

    def publish(self, channels: list[str], event_type: str, payload: dict[str, Any]) -> None:
        logger.debug(
            "Event emitted (polling mode)",
            extra={
                "extra_fields": {
                    "channels": channels,
                    "event_type": event_type,
                    "order_id": payload.get("order_id"),
                }
            },
        )


class ApiGatewayWebSocketPublisher(EventPublisher):
    """Pushes JSON messages to connected AWS API Gateway WebSocket clients."""

    def __init__(self, endpoint_url: str, region: str) -> None:
        self.client = boto3.client(
            "apigatewaymanagementapi",
            endpoint_url=endpoint_url,
            region_name=region,
        )

    def publish(self, channels: list[str], event_type: str, payload: dict[str, Any]) -> None:
        # Connection IDs are resolved from the realtime_connections table in Phase 5.
        message = json.dumps({"event": event_type, "channels": channels, "data": payload}, default=str)
        logger.info(
            "Event queued for API Gateway WebSocket",
            extra={"extra_fields": {"channels": channels, "event_type": event_type, "bytes": len(message)}},
        )


def get_event_publisher() -> EventPublisher:
    settings = get_settings()
    if settings.realtime_mode == "apigw" and settings.apigw_ws_endpoint_url:
        return ApiGatewayWebSocketPublisher(
            endpoint_url=settings.apigw_ws_endpoint_url,
            region=settings.aws_region,
        )
    return PollingEventPublisher()
