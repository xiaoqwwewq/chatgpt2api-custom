from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Sequence

from sqlalchemy import Column, Integer, String, Text, or_, text
from sqlalchemy.orm import sessionmaker

from services.application_database import (
    DatabaseBase,
    initialize_application_database,
    resolve_database_url,
)


class CredentialRecordModel(DatabaseBase):
    __tablename__ = "credential_records"

    id = Column(Integer, primary_key=True, autoincrement=True)
    credential_id = Column(String(64), unique=True, nullable=False, index=True)
    email = Column(String(320), nullable=False)
    email_key = Column(String(320), unique=True, nullable=False, index=True)
    data = Column(Text, nullable=False)


class CredentialRepository:
    """Persistence for Credential Records, owned separately from the Account Repository."""

    def __init__(self, database_url: str | None = None) -> None:
        self.database_url = database_url or resolve_database_url()
        self.engine = initialize_application_database(self.database_url)
        self.Session = sessionmaker(bind=self.engine, expire_on_commit=False)

    @staticmethod
    def _serialize(record: dict[str, Any]) -> str:
        payload = {
            key: record.get(key)
            for key in (
                "password",
                "twofa",
                "notes",
                "account_id",
                "created_at",
                "updated_at",
            )
        }
        return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))

    @staticmethod
    def _deserialize(row: CredentialRecordModel) -> dict[str, Any] | None:
        try:
            payload = json.loads(row.data)
        except (TypeError, json.JSONDecodeError):
            return None
        if not isinstance(payload, dict):
            return None
        return {
            "id": str(row.credential_id),
            "email": str(row.email),
            "email_key": str(row.email_key),
            "password": str(payload.get("password") or ""),
            "twofa": str(payload.get("twofa") or ""),
            "notes": str(payload.get("notes") or ""),
            "account_id": str(payload.get("account_id") or ""),
            "created_at": str(payload.get("created_at") or ""),
            "updated_at": str(payload.get("updated_at") or ""),
        }

    def _lock(self, session: Any) -> None:
        if self.engine.dialect.name == "sqlite":
            session.execute(text("BEGIN IMMEDIATE"))
        elif self.engine.dialect.name == "postgresql":
            session.execute(
                text("SELECT pg_advisory_xact_lock(hashtext(:key))"),
                {"key": "credential_records"},
            )

    def load_all(self) -> list[dict[str, Any]]:
        session = self.Session()
        try:
            rows = session.query(CredentialRecordModel).order_by(CredentialRecordModel.id.asc()).all()
            return [
                record
                for row in rows
                if (record := self._deserialize(row)) is not None
            ]
        finally:
            session.close()

    def get(self, credential_id: str) -> dict[str, Any] | None:
        target = str(credential_id or "").strip()
        if not target:
            return None
        session = self.Session()
        try:
            row = (
                session.query(CredentialRecordModel)
                .filter(CredentialRecordModel.credential_id == target)
                .one_or_none()
            )
            return self._deserialize(row) if row is not None else None
        finally:
            session.close()

    def mutate(
        self,
        *,
        upserts: Sequence[dict[str, Any]] = (),
        delete_ids: Sequence[str] = (),
    ) -> dict[str, int]:
        upsert_list = [dict(item) for item in upserts]
        delete_list = list(dict.fromkeys(str(item or "").strip() for item in delete_ids if str(item or "").strip()))
        if not upsert_list and not delete_list:
            return {"inserted": 0, "updated": 0, "deleted": 0}

        upsert_ids = [str(item.get("id") or "").strip() for item in upsert_list]
        if any(not item for item in upsert_ids):
            raise ValueError("credential id is required")
        if len(set(upsert_ids)) != len(upsert_ids):
            raise ValueError("duplicate credential id in mutation")
        upsert_emails = [str(item.get("email_key") or "").strip() for item in upsert_list]
        if any(not item for item in upsert_emails):
            raise ValueError("email is required")
        if len(set(upsert_emails)) != len(upsert_emails):
            raise ValueError("duplicate email in mutation")
        overlap = set(upsert_ids).intersection(delete_list)
        if overlap:
            raise ValueError("credential ids cannot be deleted and upserted together")

        session = self.Session()
        try:
            self._lock(session)
            filters = []
            if upsert_ids:
                filters.append(CredentialRecordModel.credential_id.in_(upsert_ids))
            if delete_list:
                filters.append(CredentialRecordModel.credential_id.in_(delete_list))
            if upsert_emails:
                filters.append(CredentialRecordModel.email_key.in_(upsert_emails))
            rows = (
                session.query(CredentialRecordModel)
                .filter(or_(*filters))
                .all()
                if filters
                else []
            )
            by_id = {str(row.credential_id): row for row in rows}
            by_email = {str(row.email_key): row for row in rows}
            for item in upsert_list:
                existing_email_owner = by_email.get(str(item["email_key"]))
                if existing_email_owner is not None and str(existing_email_owner.credential_id) != str(item["id"]):
                    raise ValueError("邮箱已存在于凭据管理中")

            deleted = 0
            for credential_id in delete_list:
                row = by_id.get(credential_id)
                if row is not None:
                    session.delete(row)
                    deleted += 1

            inserted = 0
            updated = 0
            for item in upsert_list:
                credential_id = str(item["id"])
                serialized = self._serialize(item)
                row = by_id.get(credential_id)
                if row is None:
                    session.add(CredentialRecordModel(
                        credential_id=credential_id,
                        email=str(item.get("email") or ""),
                        email_key=str(item.get("email_key") or ""),
                        data=serialized,
                    ))
                    inserted += 1
                    continue
                changed = False
                if str(row.email) != str(item.get("email") or ""):
                    row.email = str(item.get("email") or "")
                    changed = True
                if str(row.email_key) != str(item.get("email_key") or ""):
                    row.email_key = str(item.get("email_key") or "")
                    changed = True
                if self._deserialize(row) != {**item, "id": credential_id}:
                    row.data = serialized
                    changed = True
                if changed:
                    updated += 1
            session.commit()
            return {"inserted": inserted, "updated": updated, "deleted": deleted}
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()
