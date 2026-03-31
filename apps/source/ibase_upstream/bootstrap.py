"""Source-side runtime wiring for upstream pushes."""

from __future__ import annotations

from ibase.shared import SourceAppSettings, configure_logging, load_source_settings
from ibase.up import GatewayPushClient

from .runtime import UpstreamRuntime


def build_source_runtime(settings: SourceAppSettings) -> UpstreamRuntime:
    """Assemble the source-side runtime from stdlib-only adapters."""

    return UpstreamRuntime(
        settings=settings,
        client=GatewayPushClient(
            base_url=settings.gateway_base_url,
            api_key=settings.gateway_api_key,
            timeout_seconds=settings.push_timeout_seconds,
        ),
    )


def create_source_runtime(settings: SourceAppSettings | None = None) -> UpstreamRuntime:
    """Create the local upstream runtime with resolved settings."""

    resolved_settings = settings or load_source_settings()
    configure_logging(resolved_settings.log_level)
    return build_source_runtime(resolved_settings)
