"""Source-side upstream processing package for iBase."""

from .http_client import GatewayPushClient, GatewayPushError, is_gateway_timeout_error
from .markdown import (
    MARKDOWN_CHUNK_VERSION,
    MARKDOWN_EXTRACTION_VERSION,
    MarkdownSection,
    MarkdownUnit,
    build_markdown_units,
    build_markdown_push_requests,
    split_markdown_sections,
    write_markdown_manifest,
)
from .market_intelligence import (
    MARKET_INTELLIGENCE_JSON_VERSION,
    build_market_intelligence_push_requests,
)
from .source_window import (
    SourceWindow,
    WindowedSourceFile,
    build_source_window,
    iter_windowed_source_files,
    parse_window_bound,
)

__all__ = [
    "GatewayPushClient",
    "GatewayPushError",
    "is_gateway_timeout_error",
    "MARKDOWN_CHUNK_VERSION",
    "MARKDOWN_EXTRACTION_VERSION",
    "MarkdownSection",
    "MarkdownUnit",
    "MARKET_INTELLIGENCE_JSON_VERSION",
    "SourceWindow",
    "WindowedSourceFile",
    "build_markdown_units",
    "build_market_intelligence_push_requests",
    "build_markdown_push_requests",
    "build_source_window",
    "iter_windowed_source_files",
    "parse_window_bound",
    "split_markdown_sections",
    "write_markdown_manifest",
]
