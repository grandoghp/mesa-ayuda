"""Persistencia de incidencias. Cada cambio y su historial son una transacción."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
import sqlite3

PRIORITIES = {"alta": 0, "media": 1, "baja": 2}
STATES = ("abierta", "en_curso", "resuelta")
TRANSITIONS = {"abierta": {"abierta", "en_curso", "resuelta"},
               "en_curso": {"en_curso", "abierta", "resuelta"},
               "resuelta": {"resuelta", "abierta"}}


class InvalidTicket(ValueError):
    pass


class Conflict(ValueError):
    pass


def text(value: str, name: str, limit: int, required: bool = False) -> str:
    value = value.strip()
    if len(value) > limit or (required and not value):
        raise InvalidTicket(f"{name}: entre {1 if required else 0} y {limit} caracteres")
    return value


class Store:
    def __init__(self, path: Path):
        self.path = path
        with self.connection() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS tickets (
                    id INTEGER PRIMARY KEY, title TEXT NOT NULL,
                    detail TEXT NOT NULL, priority TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'abierta', owner TEXT NOT NULL DEFAULT '',
                    revision INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS events (
                    id INTEGER PRIMARY KEY, ticket_id INTEGER NOT NULL REFERENCES tickets(id),
                    message TEXT NOT NULL, created_at TEXT NOT NULL
                );
            """)

    @contextmanager
    def connection(self):
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        try:
            with db:
                yield db
        finally:
            db.close()

    def list(self, status: str = "", query: str = "") -> list[dict]:
        if status and status not in STATES:
            raise InvalidTicket("Estado desconocido")
        with self.connection() as db:
            rows = [dict(row) for row in db.execute("SELECT * FROM tickets")]
        query = query.strip().casefold()
        rows = [r for r in rows if (not status or r["status"] == status)
                and (not query or query in (r["title"] + " " + r["detail"] + " " + r["owner"]).casefold())]
        return sorted(rows, key=lambda r: (r["status"] == "resuelta", PRIORITIES[r["priority"]], r["id"]))

    def get(self, ticket_id: int) -> dict | None:
        with self.connection() as db:
            row = db.execute("SELECT * FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
            return dict(row) if row else None

    def events(self, ticket_id: int) -> list[dict]:
        with self.connection() as db:
            return [dict(r) for r in db.execute(
                "SELECT * FROM events WHERE ticket_id = ? ORDER BY id", (ticket_id,))]

    def create(self, title: str, detail: str, priority: str, owner: str = "") -> int:
        title = text(title, "Título", 120, required=True)
        detail = text(detail, "Descripción", 2000, required=True)
        owner = text(owner, "Responsable", 80)
        if priority not in PRIORITIES:
            raise InvalidTicket("Prioridad desconocida")
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with self.connection() as db:
            cursor = db.execute("""INSERT INTO tickets
                (title, detail, priority, owner, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)""",
                                (title, detail, priority, owner, now, now))
            ticket_id = cursor.lastrowid
            db.execute("INSERT INTO events(ticket_id, message, created_at) VALUES (?, ?, ?)",
                       (ticket_id, "Incidencia creada", now))
            return ticket_id

    def update(self, ticket_id: int, revision: int, status: str, owner: str, note: str = "") -> None:
        if status not in STATES:
            raise InvalidTicket("Estado desconocido")
        owner = text(owner, "Responsable", 80)
        note = text(note, "Nota", 1000)
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
            if row is None:
                raise KeyError(ticket_id)
            if row["revision"] != revision:
                raise Conflict("La incidencia cambió en otra ventana. Recarga antes de guardar.")
            if status not in TRANSITIONS[row["status"]]:
                raise InvalidTicket("Para retomar una incidencia resuelta, primero vuelve a abrirla.")
            db.execute("""UPDATE tickets SET status = ?, owner = ?, updated_at = ?,
                          revision = revision + 1 WHERE id = ?""", (status, owner, now, ticket_id))
            message = f"Estado: {row['status']} → {status}. Responsable: {owner or 'sin asignar'}."
            if note:
                message += " Nota: " + note
            db.execute("INSERT INTO events(ticket_id, message, created_at) VALUES (?, ?, ?)",
                       (ticket_id, message, now))
