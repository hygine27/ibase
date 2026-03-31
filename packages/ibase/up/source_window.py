"""Source-side file selection for time-windowed upstream pushes."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time
import json
from pathlib import Path
import re
from zoneinfo import ZoneInfo


_ASIA_SHANGHAI = ZoneInfo("Asia/Shanghai")
_ONEPAGE_FILENAME_RE = re.compile(r"^(?P<date>\d{8})_(?P<time>\d{6})_.+\.(?:md)$")
_DIR_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_JSON_CREATE_TIME_FORMATS = (
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%dT%H:%M:%S.%f",
    "%Y-%m-%dT%H:%M:%S",
)


@dataclass(frozen=True)
class SourceWindow:
    start: datetime
    end: datetime


@dataclass(frozen=True)
class WindowedSourceFile:
    source_type: str
    file_path: Path
    effective_ts: datetime


def parse_window_bound(
    raw: str,
    *,
    is_end: bool,
    timezone: ZoneInfo = _ASIA_SHANGHAI,
) -> datetime:
    text = raw.strip()
    if not text:
        raise ValueError("window bound cannot be empty")
    if re.fullmatch(r"\d{8}", text):
        parsed_date = datetime.strptime(text, "%Y%m%d").date()
        parsed_time = time(23, 59, 59) if is_end else time(0, 0, 0)
        return datetime.combine(parsed_date, parsed_time, tzinfo=timezone)
    if re.fullmatch(r"\d{8}T\d{6}", text):
        return datetime.strptime(text, "%Y%m%dT%H%M%S").replace(tzinfo=timezone)
    raise ValueError(
        "window bound must be yyyymmdd or yyyymmddThhmmss"
    )


def build_source_window(
    *,
    start: str,
    end: str | None = None,
    now: datetime | None = None,
    timezone: ZoneInfo = _ASIA_SHANGHAI,
) -> SourceWindow:
    start_dt = parse_window_bound(start, is_end=False, timezone=timezone)
    end_dt = (
        parse_window_bound(end, is_end=True, timezone=timezone)
        if end
        else (now or datetime.now(timezone))
    )
    if end_dt < start_dt:
        raise ValueError("end must be greater than or equal to start")
    return SourceWindow(start=start_dt, end=end_dt)


def iter_windowed_source_files(
    *,
    source_root: str | Path,
    source_type: str,
    window: SourceWindow,
) -> tuple[WindowedSourceFile, ...]:
    root = Path(source_root).resolve()
    if source_type == "onepage_stock":
        return _iter_onepage_files(root / "onepage-stock", source_type, window)
    if source_type == "onepage_industry":
        return _iter_onepage_files(root / "onepage-industry", source_type, window)
    if source_type == "paperless":
        return _iter_paperless_files(root / "paperless", window)
    if source_type == "market_intelligence":
        return _iter_market_intelligence_files(root / "market-intelligence", window)
    raise ValueError(f"unsupported source_type: {source_type}")


def _iter_onepage_files(
    source_dir: Path,
    source_type: str,
    window: SourceWindow,
) -> tuple[WindowedSourceFile, ...]:
    if not source_dir.exists():
        return ()
    matched: list[WindowedSourceFile] = []
    for file_path in sorted(source_dir.rglob("*.md")):
        match = _ONEPAGE_FILENAME_RE.match(file_path.name)
        if match is None:
            continue
        effective_ts = datetime.strptime(
            f"{match.group('date')}T{match.group('time')}",
            "%Y%m%dT%H%M%S",
        ).replace(tzinfo=_ASIA_SHANGHAI)
        if window.start <= effective_ts <= window.end:
            matched.append(
                WindowedSourceFile(
                    source_type=source_type,
                    file_path=file_path,
                    effective_ts=effective_ts,
                )
            )
    return tuple(matched)


def _iter_paperless_files(
    source_dir: Path,
    window: SourceWindow,
) -> tuple[WindowedSourceFile, ...]:
    if not source_dir.exists():
        return ()
    matched: list[WindowedSourceFile] = []
    start_date = window.start.date()
    end_date = window.end.date()
    for date_dir in sorted(path for path in source_dir.iterdir() if path.is_dir()):
        if not _DIR_DATE_RE.fullmatch(date_dir.name):
            continue
        effective_date = datetime.strptime(date_dir.name, "%Y-%m-%d").date()
        if not (start_date <= effective_date <= end_date):
            continue
        effective_ts = datetime.combine(effective_date, time(0, 0, 0), tzinfo=_ASIA_SHANGHAI)
        for full_md_path in sorted(date_dir.glob("*/full.md")):
            matched.append(
                WindowedSourceFile(
                    source_type="paperless",
                    file_path=full_md_path,
                    effective_ts=effective_ts,
                )
            )
    return tuple(matched)


def _iter_market_intelligence_files(
    source_dir: Path,
    window: SourceWindow,
) -> tuple[WindowedSourceFile, ...]:
    if not source_dir.exists():
        return ()
    matched: list[WindowedSourceFile] = []
    start_date = window.start.date()
    end_date = window.end.date()
    for date_dir in sorted(path for path in source_dir.iterdir() if path.is_dir()):
        if not _DIR_DATE_RE.fullmatch(date_dir.name):
            continue
        dir_date = datetime.strptime(date_dir.name, "%Y-%m-%d").date()
        if not (start_date <= dir_date <= end_date):
            continue
        for file_path in sorted(date_dir.glob("*.json")):
            if file_path.name.endswith(".jsonl"):
                continue
            effective_ts = _load_market_intelligence_create_time(file_path)
            if effective_ts is None:
                effective_ts = datetime.combine(
                    dir_date,
                    time(0, 0, 0),
                    tzinfo=_ASIA_SHANGHAI,
                )
            if window.start <= effective_ts <= window.end:
                matched.append(
                    WindowedSourceFile(
                        source_type="market_intelligence",
                        file_path=file_path,
                        effective_ts=effective_ts,
                    )
                )
    return tuple(matched)


def _load_market_intelligence_create_time(file_path: Path) -> datetime | None:
    payload = json.loads(file_path.read_text(encoding="utf-8"))
    raw_value = payload.get("createTime")
    if not isinstance(raw_value, str):
        return None
    text = raw_value.strip()
    if not text:
        return None
    for fmt in _JSON_CREATE_TIME_FORMATS:
        try:
            return datetime.strptime(text, fmt).replace(tzinfo=_ASIA_SHANGHAI)
        except ValueError:
            continue
    return None

