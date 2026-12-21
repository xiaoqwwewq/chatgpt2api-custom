from __future__ import annotations

import json
import re
import time
import uuid
from datetime import datetime, timezone
from threading import RLock
from typing import Any

from services.account_credentials import access_token_structure_issue, decode_access_token_payload
from services.account_service import account_service
from services.account_view import account_row
from services.config import config
from services.proxy_management_service import project_proxy_assignment, proxy_management_service
from services.storage.credential_repository import CredentialRepository, utc_now_iso


MAX_IMPORT_CONTENT_CHARS = 10 * 1024 * 1024
MAX_IMPORT_WARNINGS = 200
_EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_REFRESH_TOKEN_EXPIRY_FIELDS = (
    "refresh_token_expires_at",
    "refresh_token_expires",
    "refresh_token_expire_at",
    "rt_expires_at",
    "refresh_expires_at",
)
_ACCOUNT_UPDATE_EXCLUDED_FIELDS = {
    "management_id",
    "access_token_fingerprints",
    "created_at",
}
_PUBLIC_ACCOUNT_PROJECTION_KEYS = (
    "pool_status",
    "pool_status_label",
    "pool_status_tone",
    "account_status_category",
    "account_status_label",
    "account_status_tone",
    "at_expiry_state",
    "at_expiry_label",
    "at_expiry_tone",
    "at_expires_at",
    "at_expires_at_iso",
    "at_expires_in_seconds",
    "rt_expiry_state",
    "rt_expiry_label",
    "rt_expiry_tone",
    "rt_expires_at",
    "rt_expires_at_iso",
    "rt_expires_in_seconds",
)


def _clean(value: object) -> str:
    return str(value or "").strip()


def _email_key(value: object) -> str:
    return _clean(value).lower()


def _valid_email(value: str) -> bool:
    return bool(value) and bool(_EMAIL_PATTERN.match(value)) and len(value) <= 320


def _timestamp_seconds(value: object) -> int | None:
    if isinstance(value, (int, float)):
        timestamp = int(value)
        return timestamp // 1000 if timestamp > 10_000_000_000 else timestamp
    raw = _clean(value)
    if not raw:
        return None
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        try:
            parsed = datetime.strptime(raw, "%Y-%m-%d %H:%M:%S")
        except ValueError:
            return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return int(parsed.timestamp())


def _iso_from_unix(timestamp: int | None) -> str | None:
    if timestamp is None:
        return None
    return datetime.fromtimestamp(timestamp, timezone.utc).isoformat()


def _jwt_exp(token: object) -> int | None:
    raw = _clean(token)
    if not raw or raw.count(".") < 2:
        return None
    try:
        value = int(decode_access_token_payload(raw).get("exp") or 0)
    except (TypeError, ValueError):
        return None
    return value if value > 0 else None


def _expiry_projection(timestamp: int | None, *, label_missing: str = "未知") -> dict[str, Any]:
    if timestamp is None:
        return {
            "expires_at": None,
            "expires_at_iso": None,
            "expires_in_seconds": None,
            "expired": False,
            "state": "unknown",
            "label": label_missing,
            "tone": "neutral",
        }
    now = int(time.time())
    remaining = timestamp - now
    if remaining <= 0:
        return {
            "expires_at": timestamp,
            "expires_at_iso": _iso_from_unix(timestamp),
            "expires_in_seconds": remaining,
            "expired": True,
            "state": "expired",
            "label": "已过期",
            "tone": "error",
        }
    if remaining <= 24 * 60 * 60:
        return {
            "expires_at": timestamp,
            "expires_at_iso": _iso_from_unix(timestamp),
            "expires_in_seconds": remaining,
            "expired": False,
            "state": "expiring",
            "label": "即将到期",
            "tone": "warning",
        }
    return {
        "expires_at": timestamp,
        "expires_at_iso": _iso_from_unix(timestamp),
        "expires_in_seconds": remaining,
        "expired": False,
        "state": "valid",
        "label": "有效",
        "tone": "success",
    }


class CredentialService:
    """Owns Credential Records, their Upstream Account linkage, and import/export."""

    def __init__(self, repository: CredentialRepository | None = None) -> None:
        self._repository = repository
        self._lock = RLock()

    @property
    def repository(self) -> CredentialRepository:
        if self._repository is None:
            self._repository = CredentialRepository()
        return self._repository

    @staticmethod
    def _account_emails(account: dict[str, Any]) -> list[str]:
        emails: list[str] = []

        def append(value: object) -> None:
            text = _email_key(value)
            if text and text not in emails:
                emails.append(text)

        append(account.get("email"))
        access_payload = decode_access_token_payload(_clean(account.get("access_token")))
        profile_claim = access_payload.get("https://api.openai.com/profile")
        if isinstance(profile_claim, dict):
            append(profile_claim.get("email"))
        id_payload = decode_access_token_payload(_clean(account.get("id_token")))
        append(id_payload.get("email"))
        return emails

    @classmethod
    def _account_hint_ids(cls, account: dict[str, Any]) -> list[str]:
        ids: list[str] = []
        for key in ("management_id", "account_id", "user_id"):
            value = _clean(account.get(key)).lower()
            if value and value not in ids:
                ids.append(value)
        return ids

    def _build_account_index(self) -> dict[str, Any]:
        accounts = account_service.list_accounts()
        # Same-email accounts can contain both a Web Session and a Codex OAuth
        # account. Keep the Web Session account first so linking, projections,
        # credential write-back and full-import email matching use it first.
        accounts = sorted(
            accounts,
            key=lambda account: (
                0 if _clean(account.get("source_type")).lower() in {"", "web"} else 1
            ),
        )
        by_email: dict[str, list[dict[str, Any]]] = {}
        by_hint: dict[str, dict[str, Any]] = {}
        for account in accounts:
            for email in self._account_emails(account):
                bucket = by_email.setdefault(email, [])
                token = _clean(account.get("access_token"))
                if all(_clean(item.get("access_token")) != token for item in bucket):
                    bucket.append(account)
            for hint in self._account_hint_ids(account):
                by_hint.setdefault(hint, account)
        return {"by_email": by_email, "by_hint": by_hint}

    @staticmethod
    def _linked_accounts(record: dict[str, Any], index: dict[str, Any]) -> list[dict[str, Any]]:
        key = _email_key(record.get("email_key") or record.get("email"))
        matches = list(index["by_email"].get(key) or [])
        if not matches:
            hint = _clean(record.get("account_id")).lower()
            if hint and hint in index["by_hint"]:
                matches = [index["by_hint"][hint]]
        return matches

    @staticmethod
    def _refresh_token_expires_at(account: dict[str, Any]) -> int | None:
        for field in _REFRESH_TOKEN_EXPIRY_FIELDS:
            timestamp = _timestamp_seconds(account.get(field))
            if timestamp is not None:
                return timestamp
        return _jwt_exp(account.get("refresh_token"))

    @staticmethod
    def _group_names() -> dict[str, str]:
        groups = config.get().get("account_groups")
        groups = groups if isinstance(groups, list) else []
        return {
            _clean(group.get("id")): _clean(group.get("name")) or _clean(group.get("id"))
            for group in groups
            if isinstance(group, dict) and _clean(group.get("id"))
        }

    def _account_projection(
        self,
        account: dict[str, Any],
        *,
        group_names: dict[str, str],
    ) -> dict[str, Any]:
        group_id = _clean(account.get("group_id"))
        row = account_row(
            account,
            available=bool(account_service.is_image_account_available(account)),
            unlimited_quota=bool(account_service.is_unlimited_image_quota_account(account)),
            group_name=group_names.get(group_id, group_id),
        )
        at_timestamp = row.get("access_token_expires_at")
        rt_timestamp = self._refresh_token_expires_at(account)
        at_projection = _expiry_projection(int(at_timestamp) if isinstance(at_timestamp, (int, float)) else None)
        rt_projection = _expiry_projection(rt_timestamp)
        account_emails = self._account_emails(account)
        return {
            "id": _clean(row.get("id")),
            "management_id": _clean(row.get("id")),
            "account_id": _clean(account.get("account_id")) or _clean(row.get("user_id")),
            "user_id": _clean(row.get("user_id")),
            "email": _clean(account.get("email")) or (account_emails[0] if account_emails else ""),
            "display_name": _clean(row.get("display_name")),
            "plan_label": _clean(row.get("plan_label")),
            "source_label": _clean(row.get("source_label")),
            "status_category": _clean(row.get("status_category")),
            "status_label": _clean(row.get("status_label")),
            "status_tone": _clean(row.get("status_tone")),
            "status_reason": _clean(row.get("status_reason")),
            "available": bool(row.get("available")),
            "enabled": bool(row.get("enabled")),
            "access_token_status": _clean(row.get("access_token_status")),
            "access_token_label": _clean(row.get("access_token_label")),
            "access_token_tone": _clean(row.get("access_token_tone")),
            "access_token_expires_at": at_projection["expires_at"],
            "access_token_expires_at_iso": at_projection["expires_at_iso"],
            "refresh_token_status": _clean(row.get("refresh_token_status")),
            "refresh_token_label": _clean(row.get("refresh_token_label")),
            "refresh_token_tone": _clean(row.get("refresh_token_tone")),
            "refresh_token_expires_at": rt_projection["expires_at"],
            "refresh_token_expires_at_iso": rt_projection["expires_at_iso"],
            "group_id": group_id,
            "group_name": _clean(row.get("group_name")),
            "proxy_label": _clean(row.get("proxy_label")),
            "quota_label": _clean(row.get("quota_label")),
            "quota_reset_at": row.get("quota_reset_at"),
            "success_count": int(row.get("success_count") or 0),
            "failure_count": int(row.get("failure_count") or 0),
            "created_at": row.get("created_at"),
            "last_used_at": row.get("last_used_at"),
        }

    def _project_record(
        self,
        record: dict[str, Any],
        index: dict[str, Any],
        *,
        group_names: dict[str, str],
    ) -> dict[str, Any]:
        linked_accounts = self._linked_accounts(record, index)
        account_projection = (
            self._account_projection(linked_accounts[0], group_names=group_names)
            if linked_accounts
            else None
        )
        in_pool = account_projection is not None
        at_projection = _expiry_projection(
            account_projection["access_token_expires_at"] if account_projection else None,
            label_missing="—" if not in_pool else "未知",
        )
        rt_projection = _expiry_projection(
            account_projection["refresh_token_expires_at"] if account_projection else None,
            label_missing="—" if not in_pool else "未知",
        )
        if account_projection is not None:
            account_projection.update({
                "at_expiry_state": at_projection["state"],
                "at_expiry_label": at_projection["label"],
                "at_expiry_tone": at_projection["tone"],
                "at_expires_at": at_projection["expires_at"],
                "at_expires_at_iso": at_projection["expires_at_iso"],
                "at_expires_in_seconds": at_projection["expires_in_seconds"],
                "at_expired": at_projection["expired"],
                "rt_expiry_state": rt_projection["state"],
                "rt_expiry_label": rt_projection["label"],
                "rt_expiry_tone": rt_projection["tone"],
                "rt_expires_at": rt_projection["expires_at"],
                "rt_expires_at_iso": rt_projection["expires_at_iso"],
                "rt_expires_in_seconds": rt_projection["expires_in_seconds"],
                "rt_expired": rt_projection["expired"],
            })
        account_id = (
            _clean(record.get("account_id"))
            or (account_projection or {}).get("account_id", "")
            or (account_projection or {}).get("management_id", "")
        )
        return {
            "id": _clean(record.get("id")),
            "email": _clean(record.get("email")),
            "password": str(record.get("password") or ""),
            "twofa": str(record.get("twofa") or ""),
            "notes": str(record.get("notes") or ""),
            "account_id": account_id,
            "created_at": record.get("created_at") or "",
            "updated_at": record.get("updated_at") or "",
            "pool_status": "in_pool" if in_pool else "not_in_pool",
            "pool_status_label": "已入池" if in_pool else "未入池",
            "pool_status_tone": "success" if in_pool else "neutral",
            "linked_accounts_count": len(linked_accounts),
            "account": account_projection,
            "account_status_category": (account_projection or {}).get("status_category", ""),
            "account_status_label": (account_projection or {}).get("status_label", "") or "—",
            "account_status_tone": (account_projection or {}).get("status_tone", "") or "neutral",
            "at_expiry_state": at_projection["state"],
            "at_expiry_label": at_projection["label"],
            "at_expiry_tone": at_projection["tone"],
            "at_expires_at": at_projection["expires_at"],
            "at_expires_at_iso": at_projection["expires_at_iso"],
            "at_expires_in_seconds": at_projection["expires_in_seconds"],
            "at_expired": at_projection["expired"],
            "rt_expiry_state": rt_projection["state"],
            "rt_expiry_label": rt_projection["label"],
            "rt_expiry_tone": rt_projection["tone"],
            "rt_expires_at": rt_projection["expires_at"],
            "rt_expires_at_iso": rt_projection["expires_at_iso"],
            "rt_expires_in_seconds": rt_projection["expires_in_seconds"],
            "rt_expired": rt_projection["expired"],
        }

    def _project_all(self) -> list[dict[str, Any]]:
        records = self.repository.load_all()
        index = self._build_account_index()
        group_names = self._group_names()
        return [
            self._project_record(record, index, group_names=group_names)
            for record in records
        ]

    def _project_one(self, record: dict[str, Any]) -> dict[str, Any]:
        return self._project_record(
            record,
            self._build_account_index(),
            group_names=self._group_names(),
        )

    @staticmethod
    def _summary(projections: list[dict[str, Any]]) -> dict[str, int]:
        summary = {
            "total": len(projections),
            "in_pool": 0,
            "not_in_pool": 0,
            "normal": 0,
            "limited": 0,
            "abnormal": 0,
            "disabled": 0,
            "expired": 0,
            "expiring": 0,
        }
        for item in projections:
            if item["pool_status"] == "in_pool":
                summary["in_pool"] += 1
            else:
                summary["not_in_pool"] += 1
            category = item.get("account_status_category")
            if category in {"normal", "limited", "abnormal", "disabled"}:
                summary[category] += 1
            if item.get("at_expired"):
                summary["expired"] += 1
            elif item.get("at_expiry_state") == "expiring":
                summary["expiring"] += 1
        return summary

    @staticmethod
    def _matches_filters(
        item: dict[str, Any],
        *,
        keyword: str,
        pool_status: str,
        status: str,
        at_expiry: str,
        at_expiry_minutes: int,
    ) -> bool:
        keyword_text = _clean(keyword).lower()
        if keyword_text:
            account = item.get("account") or {}
            haystack = " ".join([
                _clean(item.get("email")),
                _clean(item.get("notes")),
                _clean(item.get("account_id")),
                _clean(account.get("id")),
                _clean(account.get("account_id")),
                _clean(account.get("email")),
                _clean(account.get("user_id")),
                _clean(account.get("group_name")),
                _clean(account.get("status_label")),
                _clean(account.get("plan_label")),
            ]).lower()
            if keyword_text not in haystack:
                return False
        if pool_status in {"in_pool", "not_in_pool"} and item.get("pool_status") != pool_status:
            return False
        if status in {"normal", "limited", "abnormal", "disabled"}:
            if item.get("account_status_category") != status:
                return False
        if at_expiry == "expired":
            if not item.get("at_expired"):
                return False
        elif at_expiry == "within":
            remaining = item.get("at_expires_in_seconds")
            limit_seconds = max(0, int(at_expiry_minutes)) * 60
            if limit_seconds <= 0 or remaining is None:
                return False
            if remaining <= 0 or remaining > limit_seconds:
                return False
        return True

    def list_credentials(
        self,
        *,
        page: int = 1,
        page_size: int = 50,
        keyword: str = "",
        pool_status: str = "all",
        status: str = "all",
        at_expiry: str = "all",
        at_expiry_minutes: int = 0,
    ) -> dict[str, Any]:
        projections = self._project_all()
        summary = self._summary(projections)
        filtered = [
            item
            for item in projections
            if self._matches_filters(
                item,
                keyword=keyword,
                pool_status=pool_status,
                status=status,
                at_expiry=at_expiry,
                at_expiry_minutes=at_expiry_minutes,
            )
        ]
        safe_page = max(1, int(page or 1))
        safe_page_size = max(1, min(int(page_size or 50), 500))
        start = (safe_page - 1) * safe_page_size
        end = start + safe_page_size
        return {
            "items": filtered[start:end],
            "total": len(filtered),
            "all_total": len(projections),
            "page": safe_page,
            "page_size": safe_page_size,
            "summary": summary,
        }

    def get_credential(self, credential_id: str) -> dict[str, Any] | None:
        record = self.repository.get(credential_id)
        return self._project_one(record) if record is not None else None

    def get_record(self, credential_id: str) -> dict[str, Any] | None:
        return self.repository.get(credential_id)

    def project_record(self, record: dict[str, Any]) -> dict[str, Any]:
        return self._project_one(record)

    def list_all_projections(self) -> list[dict[str, Any]]:
        return self._project_all()

    def linked_accounts(self, record: dict[str, Any]) -> list[dict[str, Any]]:
        return self._linked_accounts(record, self._build_account_index())

    def resolve_credential_ids(
        self,
        *,
        scope: str = "selected",
        credential_ids: list[str] | None = None,
        keyword: str = "",
        pool_status: str = "all",
        status: str = "all",
        at_expiry: str = "all",
        at_expiry_minutes: int = 0,
    ) -> list[str]:
        if scope not in {"selected", "filtered", "all"}:
            raise ValueError("刷新范围无效")
        if scope == "selected":
            return list(dict.fromkeys(
                _clean(item) for item in (credential_ids or []) if _clean(item)
            ))
        projections = self._project_all()
        if scope == "filtered":
            projections = [
                item
                for item in projections
                if self._matches_filters(
                    item,
                    keyword=keyword,
                    pool_status=pool_status,
                    status=status,
                    at_expiry=at_expiry,
                    at_expiry_minutes=at_expiry_minutes,
                )
            ]
        return [_clean(item.get("id")) for item in projections if _clean(item.get("id"))]

    def lookup_by_email(self, email: str) -> dict[str, Any] | None:
        key = _email_key(email)
        if not key:
            return None
        record = next(
            (item for item in self.repository.load_all() if _email_key(item.get("email_key") or item.get("email")) == key),
            None,
        )
        return self._project_one(record) if record is not None else None

    @staticmethod
    def _normalize_credential_fields(
        *,
        email: str,
        password: str,
        twofa: str,
        notes: str,
        account_id: str,
    ) -> dict[str, str]:
        cleaned_email = _clean(email)
        if not _valid_email(cleaned_email):
            raise ValueError("邮箱格式无效")
        return {
            "email": cleaned_email,
            "email_key": cleaned_email.lower(),
            "password": str(password or ""),
            "twofa": _clean(twofa),
            "notes": _clean(notes),
            "account_id": _clean(account_id),
        }

    def create_credential(
        self,
        *,
        email: str,
        password: str = "",
        twofa: str = "",
        notes: str = "",
        account_id: str = "",
    ) -> dict[str, Any]:
        fields = self._normalize_credential_fields(
            email=email,
            password=password,
            twofa=twofa,
            notes=notes,
            account_id=account_id,
        )
        now = utc_now_iso()
        record = {
            "id": uuid.uuid4().hex,
            **fields,
            "created_at": now,
            "updated_at": now,
        }
        with self._lock:
            existing = next(
                (
                    item
                    for item in self.repository.load_all()
                    if _email_key(item.get("email_key") or item.get("email")) == fields["email_key"]
                ),
                None,
            )
            if existing is not None:
                raise CredentialConflictError("该邮箱已存在于凭据管理中")
            self.repository.mutate(upserts=[record], delete_ids=())
        return self._project_one(record)

    def update_credential(
        self,
        credential_id: str,
        updates: dict[str, Any],
    ) -> dict[str, Any] | None:
        with self._lock:
            current = self.repository.get(credential_id)
            if current is None:
                return None
            fields = self._normalize_credential_fields(
                email=updates.get("email") if updates.get("email") is not None else current.get("email", ""),
                password=updates.get("password") if updates.get("password") is not None else current.get("password", ""),
                twofa=updates.get("twofa") if updates.get("twofa") is not None else current.get("twofa", ""),
                notes=updates.get("notes") if updates.get("notes") is not None else current.get("notes", ""),
                account_id=updates.get("account_id") if updates.get("account_id") is not None else current.get("account_id", ""),
            )
            for item in self.repository.load_all():
                if _clean(item.get("id")) == _clean(credential_id):
                    continue
                if _email_key(item.get("email_key") or item.get("email")) == fields["email_key"]:
                    raise CredentialConflictError("该邮箱已存在于凭据管理中")
            updated = {
                **current,
                **fields,
                "updated_at": utc_now_iso(),
            }
            self.repository.mutate(upserts=[updated], delete_ids=())
            return self._project_one(updated)

    def delete_credentials(self, credential_ids: list[str], mode: str = "record") -> dict[str, Any]:
        if mode not in {"record", "pool", "both"}:
            raise ValueError("删除方式无效")
        requested = list(dict.fromkeys(
            _clean(item) for item in (credential_ids or []) if _clean(item)
        ))
        if not requested:
            raise ValueError("请选择要删除的凭据")
        with self._lock:
            records = self.repository.load_all()
            by_id = {_clean(item.get("id")): item for item in records}
            targets = [by_id[item] for item in requested if item in by_id]
            missing = [item for item in requested if item not in by_id]

            pool_removed = 0
            unlinked = 0
            errors: list[str] = []
            if mode in {"pool", "both"}:
                index = self._build_account_index()
                tokens: list[str] = []
                seen_tokens: set[str] = set()
                for record in targets:
                    linked = self._linked_accounts(record, index)
                    if not linked:
                        unlinked += 1
                        continue
                    for account in linked:
                        token = _clean(account.get("access_token"))
                        if token and token not in seen_tokens:
                            seen_tokens.add(token)
                            tokens.append(token)
                if tokens:
                    result = account_service.delete_accounts(tokens, return_items=False)
                    pool_removed = int(result.get("removed") or 0)
                    for token in result.get("missing_tokens") or []:
                        errors.append(f"原账号删除时未找到对应记录: {token[:12]}…")

            records_deleted = 0
            if mode in {"record", "both"}:
                deleted = self.repository.mutate(
                    delete_ids=[_clean(record.get("id")) for record in targets],
                )
                records_deleted = int(deleted.get("deleted") or 0)
        return {
            "mode": mode,
            "requested": len(requested),
            "records_deleted": records_deleted,
            "records_missing": missing,
            "pool_removed": pool_removed,
            "unlinked": unlinked,
            "errors": errors,
        }

    @staticmethod
    def _parse_import_rows(content: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]], int]:
        entries: list[dict[str, Any]] = []
        errors: list[dict[str, Any]] = []
        non_empty = 0
        for line_number, raw_line in enumerate(str(content or "").splitlines(), start=1):
            line = raw_line.strip()
            if not line:
                continue
            non_empty += 1
            try:
                account: dict[str, Any] | None = None
                if line.startswith("{"):
                    try:
                        data = json.loads(line)
                    except json.JSONDecodeError as exc:
                        raise ValueError(f"JSON 解析失败: {exc.msg}") from exc
                    if not isinstance(data, dict):
                        raise ValueError("JSON 行必须是对象")
                    raw_account = data.get("account")
                    if isinstance(raw_account, dict):
                        account = dict(raw_account)
                    elif isinstance(data.get("accounts"), list) and data["accounts"]:
                        first = data["accounts"][0]
                        if isinstance(first, dict):
                            account = dict(first)
                    email = _clean(data.get("email") or (account or {}).get("email"))
                    password = str(
                        data.get("password")
                        if data.get("password") is not None
                        else (account or {}).get("password") or ""
                    )
                    twofa = _clean(
                        data.get("twofa")
                        or data.get("twofa_secret")
                        or data.get("totp_secret")
                    )
                    notes = _clean(data.get("notes"))
                    account_id = _clean(data.get("account_id"))
                else:
                    parts = line.split("----", 2)
                    if len(parts) < 3:
                        raise ValueError("格式应为 邮箱----密码----2FA")
                    email = _clean(parts[0])
                    password = parts[1].strip()
                    twofa = _clean(parts[2])
                    notes = ""
                    account_id = ""
                if not _valid_email(email):
                    raise ValueError("邮箱格式无效")
                entries.append({
                    "line": line_number,
                    "email": email,
                    "email_key": email.lower(),
                    "password": password,
                    "twofa": twofa,
                    "notes": notes,
                    "account_id": account_id,
                    "account": account,
                })
            except ValueError as exc:
                errors.append({"line": line_number, "message": str(exc)})
        return entries, errors, non_empty

    @staticmethod
    def _account_group_ids() -> set[str]:
        groups = config.get().get("account_groups")
        groups = groups if isinstance(groups, list) else []
        return {
            _clean(group.get("id"))
            for group in groups
            if isinstance(group, dict) and _clean(group.get("id"))
        }

    @staticmethod
    def _proxy_group_ids() -> set[str]:
        try:
            return {
                _clean(group.id)
                for group in proxy_management_service.list_groups().groups
                if _clean(group.id)
            }
        except Exception:
            return set()

    @classmethod
    def _apply_reference_fallbacks(
        cls,
        payload: dict[str, Any],
        warnings: list[str],
        *,
        email: str,
    ) -> dict[str, Any]:
        result = dict(payload)
        group_id = _clean(result.get("group_id"))
        if group_id and group_id not in cls._account_group_ids():
            warnings.append(f"{email}: 账号组 {group_id} 不存在，已降级为未分组")
            result.pop("group_id", None)

        raw_proxy = _clean(result.get("proxy"))
        legacy_group_id = _clean(result.get("proxy_group_id"))
        if raw_proxy or legacy_group_id:
            try:
                projection = project_proxy_assignment(
                    raw_proxy,
                    legacy_group_id=legacy_group_id,
                )
                if projection.mode in {"group", "profile"} and projection.group_id:
                    if projection.group_id not in cls._proxy_group_ids():
                        warnings.append(f"{email}: 代理组 {projection.group_id} 不存在，已降级为默认出口")
                        result["proxy"] = ""
                        result.pop("proxy_group_id", None)
            except Exception:
                warnings.append(f"{email}: 代理配置无法识别，已降级为默认出口")
                result["proxy"] = ""
                result.pop("proxy_group_id", None)
        return result

    def _import_account_payload(
        self,
        entry: dict[str, Any],
        *,
        account_action: str,
        warnings: list[str],
        errors: list[dict[str, Any]],
    ) -> str:
        raw_payload = entry.get("account")
        if not isinstance(raw_payload, dict):
            return "not_provided"
        payload = dict(raw_payload)
        access_token = _clean(payload.get("access_token") or payload.get("accessToken"))
        if not access_token:
            warnings.append(f"{entry['email']}: 完整版账号信息缺少 access_token，已跳过原账号导入")
            return "failed"
        payload.pop("accessToken", None)
        token_issue = access_token_structure_issue(access_token)
        if token_issue:
            errors.append({
                "line": entry["line"],
                "message": f"原账号 access_token 无效: {token_issue}",
            })
            return "failed"
        payload["access_token"] = access_token
        if not _clean(payload.get("email")):
            payload["email"] = entry["email"]
        payload = self._apply_reference_fallbacks(payload, warnings, email=entry["email"])

        existing = account_service.get_account(access_token)
        if existing is None:
            index = self._build_account_index()
            matches = index["by_email"].get(entry["email_key"]) or []
            if matches:
                existing = matches[0]
        if existing is None:
            try:
                result = account_service.add_account_items(
                    [payload],
                    return_items=False,
                    restore=True,
                )
            except Exception as exc:
                errors.append({"line": entry["line"], "message": f"原账号新增失败: {_clean(exc) or '未知错误'}"})
                return "failed"
            return "added" if int(result.get("added") or 0) > 0 else "skipped"

        if account_action == "skip":
            warnings.append(f"{entry['email']}: 原账号管理中已存在该账号，已跳过（按原账号覆盖选项）")
            return "skipped"

        current_token = _clean(existing.get("access_token"))
        updates = {
            key: value
            for key, value in payload.items()
            if key not in _ACCOUNT_UPDATE_EXCLUDED_FIELDS
        }
        try:
            updated = account_service.update_account(current_token, updates, quiet=True)
        except Exception as exc:
            errors.append({"line": entry["line"], "message": f"原账号更新失败: {_clean(exc) or '未知错误'}"})
            return "failed"
        if updated is None:
            errors.append({"line": entry["line"], "message": "原账号更新失败：账号不存在或已失效"})
            return "failed"
        return "updated"

    def import_credentials(
        self,
        *,
        content: str,
        duplicate_action: str = "skip",
        account_action: str = "skip",
        filename: str = "",
    ) -> dict[str, Any]:
        if duplicate_action not in {"skip", "update"}:
            raise ValueError("凭据重复处理方式无效")
        if account_action not in {"skip", "update"}:
            raise ValueError("原账号重复处理方式无效")
        if len(content) > MAX_IMPORT_CONTENT_CHARS:
            raise ValueError("导入内容超过大小限制")
        entries, errors, non_empty = self._parse_import_rows(content)
        if not entries and not errors:
            raise ValueError("导入内容为空")

        now = utc_now_iso()
        credential_summary = {
            "added": 0,
            "updated": 0,
            "skipped": 0,
            "invalid": len(errors),
            "parsed": len(entries),
        }
        with self._lock:
            existing_records = self.repository.load_all()
            by_email = {
                _email_key(item.get("email_key") or item.get("email")): item
                for item in existing_records
            }
            touched: dict[str, dict[str, Any]] = {}

            for entry in entries:
                key = entry["email_key"]
                current = touched.get(key) or by_email.get(key)
                if current is not None:
                    if duplicate_action == "skip":
                        credential_summary["skipped"] += 1
                        continue
                    updated = {
                        **current,
                        "email": entry["email"],
                        "email_key": key,
                        "password": entry["password"],
                        "twofa": entry["twofa"],
                        "notes": entry["notes"] or _clean(current.get("notes")),
                        "account_id": entry["account_id"] or _clean(current.get("account_id")),
                        "updated_at": now,
                    }
                    touched[key] = updated
                    credential_summary["updated"] += 1
                    continue
                created = {
                    "id": uuid.uuid4().hex,
                    "email": entry["email"],
                    "email_key": key,
                    "password": entry["password"],
                    "twofa": entry["twofa"],
                    "notes": entry["notes"],
                    "account_id": entry["account_id"],
                    "created_at": now,
                    "updated_at": now,
                }
                touched[key] = created
                credential_summary["added"] += 1

            if touched:
                self.repository.mutate(
                    upserts=list(touched.values()),
                    delete_ids=(),
                )

        account_summary = {"added": 0, "updated": 0, "skipped": 0, "failed": 0, "not_provided": 0}
        warnings: list[str] = []
        for entry in entries:
            if entry.get("account") is None:
                account_summary["not_provided"] += 1
                continue
            outcome = self._import_account_payload(
                entry,
                account_action=account_action,
                warnings=warnings,
                errors=errors,
            )
            account_summary[outcome] = account_summary.get(outcome, 0) + 1

        return {
            "filename": _clean(filename),
            "duplicate_action": duplicate_action,
            "account_action": account_action,
            "lines": non_empty,
            "credentials": credential_summary,
            "accounts": account_summary,
            "warnings": warnings[:MAX_IMPORT_WARNINGS],
            "warnings_truncated": max(0, len(warnings) - MAX_IMPORT_WARNINGS),
            "errors": errors[:MAX_IMPORT_WARNINGS],
            "errors_truncated": max(0, len(errors) - MAX_IMPORT_WARNINGS),
        }

    def export_credentials(
        self,
        *,
        scope: str = "filtered",
        credential_ids: list[str] | None = None,
        variant: str = "credentials",
        keyword: str = "",
        pool_status: str = "all",
        status: str = "all",
        at_expiry: str = "all",
        at_expiry_minutes: int = 0,
    ) -> dict[str, Any]:
        if scope not in {"filtered", "selected", "all"}:
            raise ValueError("导出范围无效")
        if variant not in {"credentials", "full"}:
            raise ValueError("导出类型无效")
        if at_expiry == "within" and int(at_expiry_minutes or 0) <= 0:
            raise ValueError("请提供有效的即将到期时间")
        records = self.repository.load_all()
        index = self._build_account_index()
        group_names = self._group_names()
        projections = [
            self._project_record(record, index, group_names=group_names)
            for record in records
        ]
        by_id = {item["id"]: item for item in projections}
        requested = len(credential_ids or []) if scope == "selected" else 0
        if scope == "selected":
            selected = [
                by_id[item]
                for item in dict.fromkeys(_clean(value) for value in (credential_ids or []))
                if item in by_id
            ]
        elif scope == "filtered":
            selected = [
                item
                for item in projections
                if self._matches_filters(
                    item,
                    keyword=keyword,
                    pool_status=pool_status,
                    status=status,
                    at_expiry=at_expiry,
                    at_expiry_minutes=at_expiry_minutes,
                )
            ]
        else:
            selected = projections

        timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        if variant == "credentials":
            lines = [
                f"{item['email']}----{item['password']}----{item['twofa']}"
                for item in selected
            ]
            content = "\n".join(lines) + ("\n" if lines else "")
            return {
                "content": content,
                "media_type": "text/plain; charset=utf-8",
                "filename": f"credentials-{timestamp}.txt",
                "exported": len(selected),
                "requested": requested or len(selected),
                "skipped": max(0, requested - len(selected)) if scope == "selected" else 0,
            }

        records_by_id = {_clean(record.get("id")): record for record in records}
        lines: list[str] = []
        for item in selected:
            record = records_by_id.get(item["id"], {})
            linked = self._linked_accounts(record, index)
            account_export: dict[str, Any] | None = None
            if linked:
                exported = account_service.build_export_items(
                    [_clean(linked[0].get("access_token"))],
                    full=True,
                )
                if exported:
                    account_export = exported[0]
            payload = {
                "email": item["email"],
                "password": item["password"],
                "twofa": item["twofa"],
                "notes": item["notes"],
                "account_id": item["account_id"],
                "created_at": item["created_at"],
                "updated_at": item["updated_at"],
                "account": account_export,
                "account_projection": {
                    key: item.get(key)
                    for key in _PUBLIC_ACCOUNT_PROJECTION_KEYS
                },
            }
            lines.append(json.dumps(payload, ensure_ascii=False, separators=(",", ":")))
        content = "\n".join(lines) + ("\n" if lines else "")
        return {
            "content": content,
            "media_type": "application/x-ndjson; charset=utf-8",
            "filename": f"credentials-full-{timestamp}.jsonl",
            "exported": len(selected),
            "requested": requested or len(selected),
            "skipped": max(0, requested - len(selected)) if scope == "selected" else 0,
        }


class CredentialConflictError(ValueError):
    """Raised when a Credential Record conflicts with an existing record."""


credential_service = CredentialService()
