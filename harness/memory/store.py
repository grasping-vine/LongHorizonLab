"""Transactional SQLite storage for task-local and durable memories."""

import json
import re
from pathlib import Path
import sqlite3
from typing import Any, Dict, List, Optional
from uuid import uuid4


class MemoryStore:
    """Store working records and episodic lessons in a versioned database."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as connection:
            connection.executescript(
                "CREATE TABLE IF NOT EXISTS metadata ("
                "key TEXT PRIMARY KEY, value TEXT NOT NULL);"
                "CREATE TABLE IF NOT EXISTS working_memory ("
                "id TEXT PRIMARY KEY, task_id TEXT NOT NULL, category TEXT NOT NULL, "
                "content TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);"
                "CREATE TABLE IF NOT EXISTS episodic_memory ("
                "id TEXT PRIMARY KEY, task_id TEXT NOT NULL, category TEXT NOT NULL, "
                "failure_mode TEXT NOT NULL, advice TEXT NOT NULL, "
                "evidence_trace_id TEXT NOT NULL, confidence REAL NOT NULL, "
                "generated_by TEXT NOT NULL DEFAULT 'mock', "
                "scope TEXT NOT NULL DEFAULT 'default', "
                "version INTEGER NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);"
                "CREATE TABLE IF NOT EXISTS skills ("
                "id TEXT PRIMARY KEY, name TEXT NOT NULL, category TEXT NOT NULL, "
                "description TEXT NOT NULL, steps_template TEXT NOT NULL, "
                "preconditions TEXT NOT NULL, success_count INTEGER NOT NULL, "
                "keywords TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);"
                "INSERT OR IGNORE INTO metadata(key, value) VALUES('schema_version', '2');"
                "INSERT OR IGNORE INTO metadata(key, value) VALUES('memory_version', '0');"
            )
            columns = {row["name"] for row in connection.execute(
                "PRAGMA table_info(episodic_memory)").fetchall()}
            if "generated_by" not in columns:
                connection.execute(
                    "ALTER TABLE episodic_memory ADD COLUMN generated_by "
                    "TEXT NOT NULL DEFAULT 'mock'")
            if "scope" not in columns:
                connection.execute("ALTER TABLE episodic_memory ADD COLUMN scope TEXT NOT NULL DEFAULT 'default'")
            connection.execute(
                "UPDATE metadata SET value='3' WHERE key='schema_version'")

    def _connect(self) -> sqlite3.Connection:
        """Open a connection with foreign-key checks enabled."""
        connection = sqlite3.connect(str(self.path), timeout=10.0)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    def version(self) -> int:
        """Return the current persistent memory version."""
        with self._connect() as connection:
            row = connection.execute(
                "SELECT value FROM metadata WHERE key='memory_version'"
            ).fetchone()
        return int(row["value"])

    def add_working(self, task_id: str, category: str, content: str) -> str:
        """Append a current-task item without changing episodic memory version."""
        item_id = uuid4().hex
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO working_memory(id, task_id, category, content) "
                "VALUES(?, ?, ?, ?)", (item_id, task_id, category, content)
            )
        return item_id

    def working(self, task_id: str) -> List[Dict[str, Any]]:
        """Return working items in insertion order."""
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM working_memory WHERE task_id=? ORDER BY rowid", (task_id,)
            ).fetchall()
        return [dict(row) for row in rows]

    def clear_working(self, task_id: str) -> None:
        """Discard working memory after a task has been archived."""
        with self._connect() as connection:
            connection.execute("DELETE FROM working_memory WHERE task_id=?", (task_id,))

    def add_lesson(self, category: str, failure_mode: str, advice: str,
                   evidence_trace_id: str, confidence: float = 1.0,
                   task_id: str = "", generated_by: str = "mock",
                   scope: str = "default") -> Dict[str, Any]:
        """Persist a lesson and advance the episodic memory version atomically."""
        if not 0 <= confidence <= 1:
            raise ValueError("Lesson confidence must be in [0, 1]")
        lesson_id = uuid4().hex
        with self._connect() as connection:
            current = int(connection.execute(
                "SELECT value FROM metadata WHERE key='memory_version'"
            ).fetchone()["value"])
            version = current + 1
            connection.execute(
                "INSERT INTO episodic_memory(id, task_id, category, failure_mode, advice, "
                "evidence_trace_id, confidence, version, generated_by, scope) "
                "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (lesson_id, task_id, category, failure_mode, advice,
                 evidence_trace_id, confidence, version, generated_by, scope)
            )
            connection.execute(
                "UPDATE metadata SET value=? WHERE key='memory_version'", (str(version),)
            )
        return {"lesson_id": lesson_id, "task_id": task_id, "category": category,
                "failure_mode": failure_mode, "advice": advice,
                "evidence_trace_id": evidence_trace_id, "confidence": confidence,
                "version": version, "generated_by": generated_by, "scope": scope}

    def add_reflection(self, lesson: Dict[str, Any]) -> Dict[str, Any]:
        """Persist a structured lesson while preserving its source provenance."""
        if not 0 <= lesson["confidence"] <= 1:
            raise ValueError("Lesson confidence must be in [0, 1]")
        if lesson["generated_by"] not in {"mock", "model"}:
            raise ValueError("generated_by must be mock or model")
        clean = dict(lesson)
        patterns = [
            re.compile(r"(?i)\bsk-[A-Za-z0-9_-]{8,}\b"),
            re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/-]+=*"),
            re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
            re.compile(r"(?<![\w])(?:/Users/[^\s,;]+|/home/[^\s,;]+|/root/[^\s,;]+|~/\.?(?:ssh|aws)/[^\s,;]+|[A-Za-z]:\\Users\\[^\s,;]+)"),
        ]
        count = 0
        for field in ("category", "failure_mode", "advice"):
            value = clean.get(field)
            if isinstance(value, str):
                for pattern in patterns:
                    value, replacements = pattern.subn("[REDACTED]", value)
                    count += replacements
                clean[field] = value
        persisted = self.add_lesson(
            category=clean["category"], failure_mode=clean["failure_mode"],
            advice=clean["advice"], evidence_trace_id=clean["evidence_trace_id"],
            confidence=clean["confidence"], task_id=clean.get("task_id", ""),
            generated_by=clean["generated_by"], scope=clean.get("scope", "default"),
        )
        persisted["redaction_count"] = count
        return persisted

    def add_skill(self, skill: Dict[str, Any], keywords: List[str]) -> Dict[str, Any]:
        """Insert a skill or increment success_count for its existing identity."""
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM skills WHERE name=? AND category=?",
                (skill["name"], skill["category"]),
            ).fetchone()
            if row:
                skill_id = row["id"]
                success_count = int(row["success_count"]) + 1
                connection.execute(
                    "UPDATE skills SET description=?, steps_template=?, preconditions=?, "
                    "success_count=?, keywords=? WHERE id=?",
                    (skill["description"],
                     json.dumps(skill["steps_template"], ensure_ascii=False),
                     skill["preconditions"], success_count,
                     json.dumps(keywords, ensure_ascii=False), skill_id),
                )
            else:
                skill_id = uuid4().hex
                success_count = 1
                connection.execute(
                    "INSERT INTO skills(id, name, category, description, steps_template, "
                    "preconditions, success_count, keywords) VALUES(?, ?, ?, ?, ?, ?, ?, ?)",
                    (skill_id, skill["name"], skill["category"], skill["description"],
                     json.dumps(skill["steps_template"], ensure_ascii=False),
                     skill["preconditions"], success_count,
                     json.dumps(keywords, ensure_ascii=False)),
                )
        return {**skill, "skill_id": skill_id, "success_count": success_count,
                "keywords": keywords}

    def skills(self, category: Optional[str] = None) -> List[Dict[str, Any]]:
        """Return skill records with decoded action templates and keywords."""
        with self._connect() as connection:
            if category is None:
                rows = connection.execute("SELECT * FROM skills ORDER BY rowid").fetchall()
            else:
                rows = connection.execute(
                    "SELECT * FROM skills WHERE category=? ORDER BY rowid", (category,)
                ).fetchall()
        result = []
        for row in rows:
            skill = dict(row)
            skill["skill_id"] = skill.pop("id")
            skill["steps_template"] = json.loads(skill["steps_template"])
            skill["keywords"] = json.loads(skill["keywords"])
            result.append(skill)
        return result

    def lessons(self, category: Optional[str] = None, scope: Optional[str] = "default") -> List[Dict[str, Any]]:
        """List episodic lessons for snapshot export and inspection."""
        with self._connect() as connection:
            if scope is None and category is None:
                rows = connection.execute("SELECT * FROM episodic_memory ORDER BY version").fetchall()
            elif scope is None:
                rows = connection.execute(
                    "SELECT * FROM episodic_memory WHERE category=? ORDER BY version", (category,)
                ).fetchall()
            elif category is None:
                rows = connection.execute(
                    "SELECT * FROM episodic_memory WHERE scope=? ORDER BY version", (scope,)
                ).fetchall()
            else:
                rows = connection.execute(
                    "SELECT * FROM episodic_memory WHERE category=? AND scope=? ORDER BY version",
                    (category, scope)
                ).fetchall()
        result = []
        for row in rows:
            lesson = dict(row)
            lesson["lesson_id"] = lesson.pop("id")
            result.append(lesson)
        return result

    def export_snapshot(self, directory: Path) -> None:
        """Export a deterministic SQLite backup and readable lesson manifest."""
        directory.mkdir(parents=True, exist_ok=True)
        destination = directory / "memory.sqlite3"
        with self._connect() as source, sqlite3.connect(str(destination)) as target:
            source.backup(target)
        manifest = {"schema_version": 3, "memory_version": self.version(),
                    "lessons": self.lessons(scope=None)}
        manifest["skills"] = self.skills()
        (directory / "memory.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
