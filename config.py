"""Runtime configuration for the XHS ADB crawler.

This file provides safe local defaults so the project can start without
additional manual setup. Values can be overridden with environment
variables when needed.
"""

from __future__ import annotations

import os
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent


def _get_bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _get_int(name: str, default: int) -> int:
    value = os.getenv(name)
    if value is None:
        return default
    try:
        return int(value)
    except ValueError:
        return default


ADB_PATH = os.getenv("ADB_PATH", "adb")
DEVICE_SERIAL = os.getenv("DEVICE_SERIAL", "")
DEVICE_SCREENSHOT_PATH = os.getenv("DEVICE_SCREENSHOT_PATH", "/sdcard/xhs_screen.png")
DEVICE_UI_DUMP_PATH = os.getenv("DEVICE_UI_DUMP_PATH", "/sdcard/xhs_ui.xml")

XHS_PACKAGE = os.getenv("XHS_PACKAGE", "com.xingin.xhs")
XHS_MAIN_ACTIVITY = os.getenv(
    "XHS_MAIN_ACTIVITY",
    "com.xingin.xhs/.index.v2.IndexActivityV2",
)
XHS_NOTE_DEEPLINK = os.getenv(
    "XHS_NOTE_DEEPLINK",
    "xhsdiscover://item/detail?id={note_id}",
)

OUTPUT_DIR = os.getenv("OUTPUT_DIR", str(BASE_DIR / "data"))
CSV_NOTES_FILE = os.getenv("CSV_NOTES_FILE", "notes.csv")
CSV_COMMENTS_FILE = os.getenv("CSV_COMMENTS_FILE", "comments.csv")
SCREENSHOT_SAVE = _get_bool("SCREENSHOT_SAVE", False)

WAIT_SHORT = float(os.getenv("WAIT_SHORT", "0.6"))
WAIT_MEDIUM = float(os.getenv("WAIT_MEDIUM", "1.5"))
WAIT_LONG = float(os.getenv("WAIT_LONG", "3.0"))

SCROLL_STEP_PX = _get_int("SCROLL_STEP_PX", 600)
SCROLL_DURATION_MS = _get_int("SCROLL_DURATION_MS", 260)

MAX_COMMENT_SCROLLS = _get_int("MAX_COMMENT_SCROLLS", 15)
MAX_SEARCH_RESULTS = _get_int("MAX_SEARCH_RESULTS", 20)
MAX_FEED_NOTES = _get_int("MAX_FEED_NOTES", 10)

MYSQL_OUTPUT = _get_bool("MYSQL_OUTPUT", False)
MYSQL_HOST = os.getenv("MYSQL_HOST", "127.0.0.1")
MYSQL_PORT = _get_int("MYSQL_PORT", 3306)
MYSQL_USER = os.getenv("MYSQL_USER", "root")
MYSQL_PASSWORD = os.getenv("MYSQL_PASSWORD", "")
MYSQL_DATABASE = os.getenv("MYSQL_DATABASE", "xhs")
MYSQL_CHARSET = os.getenv("MYSQL_CHARSET", "utf8mb4")