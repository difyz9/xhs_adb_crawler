"""csv_storage.py — 将笔记与评论数据存入本地 CSV 文件。"""

import csv
import json
import logging
import os
from typing import Dict, List

import config
from models.comment import Comment
from models.note import Note

logger = logging.getLogger(__name__)


NOTE_FIELDS = [
    "note_id",
    "title",
    "content",
    "note_type",
    "author_name",
    "author_id",
    "like_count",
    "collect_count",
    "comment_count",
    "tags",
    "topics",
    "publish_time",
    "crawled_at",
    "note_url",
    "source_keyword",
    "screenshot_path",
]

COMMENT_FIELDS = [
    "note_id",
    "comment_index",
    "author_name",
    "author_id",
    "content",
    "like_count",
    "publish_time",
    "sub_comments",
    "crawled_at",
]


class CsvStorage:
    def __init__(self, output_dir: str = config.OUTPUT_DIR):
        os.makedirs(output_dir, exist_ok=True)
        self.notes_file = os.path.join(output_dir, config.CSV_NOTES_FILE)
        self.comments_file = os.path.join(output_dir, config.CSV_COMMENTS_FILE)
        logger.info("CSV 文件: %s, %s", self.notes_file, self.comments_file)

    def save_note(self, note: Note):
        rows = self._load_rows(self.notes_file, NOTE_FIELDS)
        note_row = self._note_to_row(note)
        note_key = note.note_id or self._fallback_note_key(note_row)

        replaced = False
        for index, existing in enumerate(rows):
            existing_key = existing.get("note_id") or self._fallback_note_key(existing)
            if existing_key == note_key:
                rows[index] = note_row
                replaced = True
                break

        if not replaced:
            rows.append(note_row)

        self._write_rows(self.notes_file, NOTE_FIELDS, rows)
        logger.debug("保存笔记到 CSV: %s", note.note_id or note.title[:20])

    def save_notes(self, notes: List[Note]):
        for note in notes:
            self.save_note(note)

    def save_comments(self, note_id: str, comments: List[Comment]):
        rows = self._load_rows(self.comments_file, COMMENT_FIELDS)
        existing_keys = {self._comment_key(row) for row in rows}

        added_count = 0
        for comment in comments:
            row = self._comment_to_row(note_id, comment)
            row_key = self._comment_key(row)
            if row_key in existing_keys:
                continue
            rows.append(row)
            existing_keys.add(row_key)
            added_count += 1

        self._write_rows(self.comments_file, COMMENT_FIELDS, rows)
        logger.info("保存 %d 条评论到 CSV (note_id=%s)", added_count, note_id)

    def close(self):
        return None

    @staticmethod
    def _note_to_row(note: Note) -> Dict[str, str]:
        data = note.to_dict()
        data["tags"] = json.dumps(data.get("tags", []), ensure_ascii=False)
        data["topics"] = json.dumps(data.get("topics", []), ensure_ascii=False)
        return {field: data.get(field, "") for field in NOTE_FIELDS}

    @staticmethod
    def _comment_to_row(note_id: str, comment: Comment) -> Dict[str, str]:
        data = comment.to_dict()
        data["note_id"] = note_id or data.get("note_id", "")
        data["sub_comments"] = json.dumps(data.get("sub_comments", []), ensure_ascii=False)
        return {field: data.get(field, "") for field in COMMENT_FIELDS}

    @staticmethod
    def _fallback_note_key(row: Dict[str, str]) -> str:
        return f"{row.get('author_name', '')}||{row.get('title', '')}"

    @staticmethod
    def _comment_key(row: Dict[str, str]) -> str:
        return "||".join([
            row.get("note_id", ""),
            row.get("author_name", ""),
            row.get("content", ""),
            str(row.get("comment_index", "")),
        ])

    @staticmethod
    def _load_rows(path: str, fieldnames: List[str]) -> List[Dict[str, str]]:
        if not os.path.exists(path):
            return []

        try:
            with open(path, "r", encoding="utf-8-sig", newline="") as file_obj:
                reader = csv.DictReader(file_obj)
                if reader.fieldnames is None:
                    return []
                return [
                    {field: row.get(field, "") for field in fieldnames}
                    for row in reader
                ]
        except OSError:
            return []

    @staticmethod
    def _write_rows(path: str, fieldnames: List[str], rows: List[Dict[str, str]]):
        with open(path, "w", encoding="utf-8-sig", newline="") as file_obj:
            writer = csv.DictWriter(file_obj, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)