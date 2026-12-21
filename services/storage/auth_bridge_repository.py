from __future__ import annotations

import copy
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import Column, DateTime, Integer, JSON, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import sessionmaker

from services.application_database import (
    DatabaseBase,
    initialize_application_database,
    resolve_database_url,
)


class AuthBridgeStateModel(DatabaseBase):
    __tablename__ = "auth_bridge_state"

    id = Column(Integer, primary_key=True)
    settings = Column(JSON().with_variant(JSONB, "postgresql"), nullable=False)
    updated_at = Column(DateTime(timezone=True), nullable=False)


class AuthBridgeRepository:
    """Persistence for gpt-auth-bridge refresh settings, owned independently."""

    def __init__(self, database_url: str | None = None) -> None:
        self.database_url = database_url or resolve_database_url()
        self.engine = initialize_application_database(self.database_url)
        self.Session = sessionmaker(bind=self.engine, expire_on_commit=False)

    def _lock(self, session: Any) -> None:
        if self.engine.dialect.name == "sqlite":
            session.execute(text("BEGIN IMMEDIATE"))
        elif self.engine.dialect.name == "postgresql":
            session.execute(
                text("SELECT pg_advisory_xact_lock(hashtext(:key))"),
                {"key": "auth_bridge_state"},
            )

    def get_settings(self) -> dict[str, Any]:
        session = self.Session()
        try:
            row = session.get(AuthBridgeStateModel, 1)
            return copy.deepcopy(row.settings) if row is not None and isinstance(row.settings, dict) else {}
        finally:
            session.close()

    def update_settings(self, patch: dict[str, Any]) -> dict[str, Any]:
        updates = copy.deepcopy(dict(patch))
        session = self.Session()
        try:
            self._lock(session)
            row = session.get(AuthBridgeStateModel, 1, with_for_update=True)
            result = copy.deepcopy(row.settings) if row is not None and isinstance(row.settings, dict) else {}
            result.update(updates)
            now = datetime.now(timezone.utc)
            if row is None:
                session.add(AuthBridgeStateModel(id=1, settings=result, updated_at=now))
            elif row.settings != result:
                row.settings = result
                row.updated_at = now
            session.commit()
            return copy.deepcopy(result)
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()
