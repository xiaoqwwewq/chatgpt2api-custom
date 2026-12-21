from __future__ import annotations

import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Any

from services.account_service import account_service
from services.credential_service import credential_service
from services.storage.auth_bridge_repository import AuthBridgeRepository
from utils.log import logger


DEFAULT_BRIDGE_URL = "http://127.0.0.1:4173"
DEFAULT_SETTINGS: dict[str, Any] = {
    "enabled": True,
    "interval_minutes": 10,
    "threshold_minutes": 24 * 60,
    "concurrency": 1,
    "auto_create": True,
    "mode": "session",
}
SETTING_RANGES: dict[str, tuple[int, int]] = {
    "interval_minutes": (1, 10080),
    "threshold_minutes": (1, 43200),
    "concurrency": (1, 5),
}
BRIDGE_HEALTH_TIMEOUT_SECS = 10
BRIDGE_REFRESH_TIMEOUT_SECS = 960
BRIDGE_RESPONSE_MAX_BYTES = 4 * 1024 * 1024
BRIDGE_HEALTH_CACHE_SECONDS = 10.0
FAILURE_COOLDOWN_SECONDS = 30 * 60
SCHEDULER_INITIAL_DELAY_SECS = 30.0


class AuthBridgeError(RuntimeError):
    """Expected bridge or refresh error safe to expose to an API caller."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int = 0,
        logs: list[dict[str, Any]] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = int(status_code or 0)
        self.logs = list(logs or [])


def _clean(value: object) -> str:
    return str(value or "").strip()


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _iso_from_epoch(value: float | None) -> str | None:
    if value is None:
        return None
    return datetime.fromtimestamp(float(value), timezone.utc).isoformat()


def _as_bool(value: object, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in {"1", "true", "yes", "on"}:
            return True
        if lowered in {"0", "false", "no", "off"}:
            return False
    if isinstance(value, (int, float)):
        return bool(value)
    return default


def _error_text_from_payload(payload: object) -> str:
    if not isinstance(payload, dict):
        return ""
    detail = payload.get("detail")
    if isinstance(detail, dict):
        return _clean(detail.get("error") or detail.get("message"))
    if isinstance(detail, str):
        return _clean(detail)
    message = _clean(payload.get("error") or payload.get("message"))
    if message:
        code = _clean(payload.get("code"))
        return f"{code} · {message}" if code and code not in message else message
    failure = payload.get("validationFailure")
    if isinstance(failure, dict) and _clean(failure.get("code")):
        return _clean(failure.get("code"))
    return ""


class AuthBridgeService:
    """Owns gpt-auth-bridge manual refresh, session-token write-back and scheduler."""

    def __init__(self, repository: AuthBridgeRepository | None = None) -> None:
        self._repository = repository
        self._state_lock = threading.RLock()
        self._inflight: set[str] = set()
        self._failure_until: dict[str, float] = {}
        self._last_run: dict[str, Any] | None = None
        self._next_run_epoch: float | None = None
        self._health_cache: tuple[float, dict[str, Any]] | None = None
        self._scheduler_thread: threading.Thread | None = None
        self._scheduler_stop: threading.Event | None = None

    @property
    def repository(self) -> AuthBridgeRepository:
        if self._repository is None:
            self._repository = AuthBridgeRepository()
        return self._repository

    @property
    def base_url(self) -> str:
        configured = _clean(os.getenv("GPT_AUTH_BRIDGE_URL"))
        return (configured or DEFAULT_BRIDGE_URL).rstrip("/")

    @property
    def bridge_token(self) -> str:
        return _clean(os.getenv("GPT_AUTH_BRIDGE_TOKEN"))

    # ------------------------------------------------------------------ settings
    def _normalize_settings(self, raw: object) -> dict[str, Any]:
        source = raw if isinstance(raw, dict) else {}
        result = dict(DEFAULT_SETTINGS)
        if "enabled" in source:
            result["enabled"] = _as_bool(source.get("enabled"), bool(DEFAULT_SETTINGS["enabled"]))
        if "auto_create" in source:
            result["auto_create"] = _as_bool(source.get("auto_create"), bool(DEFAULT_SETTINGS["auto_create"]))
        for key, (minimum, maximum) in SETTING_RANGES.items():
            if key not in source:
                continue
            try:
                value = int(source.get(key))
            except (TypeError, ValueError):
                value = int(DEFAULT_SETTINGS[key])
            result[key] = max(minimum, min(maximum, value))
        if _clean(source.get("mode")) in {"session", "all"}:
            result["mode"] = _clean(source.get("mode"))
        return result

    def get_settings(self) -> dict[str, Any]:
        try:
            raw = self.repository.get_settings()
        except Exception:
            raw = {}
        return self._normalize_settings(raw)

    @staticmethod
    def _validate_setting(key: str, value: Any) -> Any:
        if key in {"enabled", "auto_create"}:
            if not isinstance(value, bool):
                raise ValueError(f"{key} 必须是布尔值")
            return value
        if key == "mode":
            normalized = _clean(value)
            if normalized not in {"session", "all"}:
                raise ValueError("mode 只能是 session 或 all")
            return normalized
        if key in SETTING_RANGES:
            if isinstance(value, bool) or not isinstance(value, int):
                raise ValueError(f"{key} 必须是整数")
            minimum, maximum = SETTING_RANGES[key]
            if value < minimum or value > maximum:
                raise ValueError(f"{key} 必须在 {minimum} 到 {maximum} 之间")
            return value
        raise ValueError(f"未知设置项: {key}")

    def update_settings(self, patch: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(patch, dict) or not patch:
            raise ValueError("没有可更新的设置")
        validated: dict[str, Any] = {}
        for key, value in patch.items():
            validated[key] = self._validate_setting(key, value)
        self.repository.update_settings(validated)
        return self.get_settings()

    # ------------------------------------------------------------------ HTTP client
    def _request_json(
        self,
        method: str,
        path: str,
        payload: dict[str, Any] | None = None,
        *,
        timeout: float,
    ) -> dict[str, Any]:
        url = f"{self.base_url}{path}"
        headers = {"Accept": "application/json"}
        token = self.bridge_token
        if token:
            headers["X-Bridge-Token"] = token
        data: bytes | None = None
        if payload is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        request = urllib.request.Request(url, data=data, headers=headers, method=method.upper())
        parsed = urllib.parse.urlsplit(url)
        try:
            if parsed.hostname in {"127.0.0.1", "localhost", "::1"}:
                opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
                response_context = opener.open(request, timeout=timeout)
            else:
                response_context = urllib.request.urlopen(request, timeout=timeout)
            with response_context as response:
                raw = response.read(BRIDGE_RESPONSE_MAX_BYTES + 1)
                if len(raw) > BRIDGE_RESPONSE_MAX_BYTES:
                    raise AuthBridgeError("gpt-auth-bridge 响应过大")
                text = raw.decode("utf-8", errors="replace")
        except urllib.error.HTTPError as exc:
            try:
                raw_error = exc.read(BRIDGE_RESPONSE_MAX_BYTES)
                parsed_error = json.loads(raw_error.decode("utf-8", errors="replace"))
            except Exception:
                parsed_error = {}
            detail = _error_text_from_payload(parsed_error) or f"HTTP {exc.code}"
            raise AuthBridgeError(f"gpt-auth-bridge 返回错误: {detail[:500]}", status_code=exc.code) from exc
        except AuthBridgeError:
            raise
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            reason = getattr(exc, "reason", exc)
            raise AuthBridgeError(f"无法连接 gpt-auth-bridge ({self.base_url}): {str(reason)[:300]}") from exc
        try:
            parsed_response = json.loads(text) if text.strip() else {}
        except json.JSONDecodeError as exc:
            raise AuthBridgeError("gpt-auth-bridge 返回了无法解析的响应") from exc
        if not isinstance(parsed_response, dict):
            raise AuthBridgeError("gpt-auth-bridge 响应格式无效")
        return parsed_response

    def bridge_status(self, *, refresh: bool = False) -> dict[str, Any]:
        now = time.monotonic()
        if not refresh:
            with self._state_lock:
                cached = self._health_cache
            if cached is not None and now - cached[0] < BRIDGE_HEALTH_CACHE_SECONDS:
                return dict(cached[1])
        try:
            payload = self._request_json("GET", "/api/ready", timeout=BRIDGE_HEALTH_TIMEOUT_SECS)
            result = {
                "reachable": True,
                "ready": bool(payload.get("ok")),
                "url": self.base_url,
                "service": _clean(payload.get("service")),
            }
            error = _error_text_from_payload(payload)
            if error:
                result["error"] = error[:500]
        except AuthBridgeError as exc:
            result = {
                "reachable": bool(exc.status_code),
                "ready": False,
                "url": self.base_url,
                "error": str(exc)[:500],
            }
        with self._state_lock:
            self._health_cache = (time.monotonic(), dict(result))
        return result

    # ------------------------------------------------------------------ refresh core
    def _claim_inflight(self, credential_id: str) -> bool:
        with self._state_lock:
            if credential_id in self._inflight:
                return False
            self._inflight.add(credential_id)
            return True

    def _release_inflight(self, credential_id: str) -> None:
        with self._state_lock:
            self._inflight.discard(credential_id)

    def _set_failure_cooldown(self, credential_id: str, failed: bool) -> None:
        with self._state_lock:
            if failed:
                self._failure_until[credential_id] = time.monotonic() + FAILURE_COOLDOWN_SECONDS
            else:
                self._failure_until.pop(credential_id, None)

    @staticmethod
    def _sanitize_message(value: object, secrets: list[str]) -> str:
        text = " ".join(_clean(value).split())
        for secret in secrets:
            if secret and len(secret) >= 3:
                text = text.replace(secret, "***")
        return text[:500]

    @staticmethod
    def _sanitize_logs(value: object, secrets: list[str]) -> list[dict[str, str]]:
        if not isinstance(value, list):
            return []
        logs: list[dict[str, str]] = []
        for item in value[-300:]:
            if not isinstance(item, dict):
                continue
            logs.append({
                "time": _clean(item.get("time"))[:64],
                "level": _clean(item.get("level") or "info")[:16],
                "msg": AuthBridgeService._sanitize_message(item.get("msg") or "", secrets),
            })
        return logs

    @staticmethod
    def _result_logs(result_item: dict[str, Any] | None) -> list[dict[str, Any]]:
        raw = result_item.get("logs") if isinstance(result_item, dict) else None
        if not isinstance(raw, list):
            return []
        return [item for item in raw if isinstance(item, dict)]

    @staticmethod
    def _extract_access_token(
        data: dict[str, Any],
        record: dict[str, Any],
        mode: str,
    ) -> dict[str, Any]:
        credential_id = _clean(record.get("id"))
        email_key = _clean(record.get("email")).lower()
        results = data.get("results")
        result_item = None
        if isinstance(results, list):
            for item in results:
                if isinstance(item, dict) and _clean(item.get("id")) == credential_id:
                    result_item = item
                    break
            if result_item is None and len(results) == 1 and isinstance(results[0], dict):
                result_item = results[0]
        result_logs = AuthBridgeService._result_logs(result_item)
        if isinstance(result_item, dict) and result_item.get("ok") is False:
            message = _clean(result_item.get("error") or result_item.get("message"))
            failure = result_item.get("validationFailure")
            if isinstance(failure, dict) and _clean(failure.get("code")):
                parts = [_clean(failure.get("code"))]
                for key in ("stage", "reason"):
                    detail = _clean(failure.get(key))
                    if detail:
                        parts.append(detail)
                tag = " / ".join(parts)
                message = f"{message} [{tag}]" if message else tag
            raise AuthBridgeError(message[:500] or "协议登录失败", logs=result_logs)

        browser_state = data.get("browserState")
        accounts = browser_state.get("accounts") if isinstance(browser_state, dict) else []
        accounts = accounts if isinstance(accounts, list) else []
        target: dict[str, Any] | None = None
        for account in accounts:
            if isinstance(account, dict) and _clean(account.get("id")) == credential_id:
                target = account
                break
        if target is None:
            for account in accounts:
                if isinstance(account, dict) and _clean(account.get("email")).lower() == email_key:
                    target = account
                    break
        if target is None and isinstance(data.get("accounts"), list):
            for account in data["accounts"]:
                if not isinstance(account, dict):
                    continue
                if _clean(account.get("id")) == credential_id or _clean(account.get("email")).lower() == email_key:
                    target = account
                    break
        if target is None:
            raise AuthBridgeError(
                _error_text_from_payload(data)[:500] or "gpt-auth-bridge 未返回账号结果",
                logs=result_logs,
            )

        if mode == "all":
            token = _clean(
                target.get("openai_access_token")
                or target.get("openaiAccessToken")
            )
            if not token:
                raise AuthBridgeError("协议登录完成但未返回 openai_access_token", logs=result_logs)
            return {
                "access_token": token,
                "refresh_token": _clean(target.get("openai_rt") or target.get("openaiRt")),
                "id_token": _clean(target.get("openai_id_token") or target.get("openaiIdToken")),
                "account_id": _clean(target.get("openai_account_id") or target.get("openaiAccountId")),
                "logs": result_logs,
            }

        token = _clean(
            target.get("session_access_token")
            or target.get("sessionAccessToken")
        )
        if not token:
            session_json = target.get("session_json") or target.get("sessionJson")
            if isinstance(session_json, str) and session_json.strip():
                try:
                    parsed = json.loads(session_json)
                except json.JSONDecodeError:
                    parsed = {}
                if isinstance(parsed, dict):
                    token = _clean(parsed.get("accessToken") or parsed.get("access_token"))
        if not token:
            raise AuthBridgeError("协议登录完成但未返回 session_access_token", logs=result_logs)
        return {
            "access_token": token,
            "refresh_token": "",
            "id_token": "",
            "account_id": "",
            "logs": result_logs,
        }

    def _call_bridge_login(self, record: dict[str, Any], mode: str) -> dict[str, Any]:
        credential_id = _clean(record.get("id"))
        email = _clean(record.get("email"))
        password = str(record.get("password") or "")
        twofa = _clean(record.get("twofa"))
        if not email or not password or not twofa:
            raise AuthBridgeError("缺少协议登录所需凭据（邮箱/密码/2FA）")
        payload = {
            "ids": [credential_id],
            "workspaceMode": mode,
            "browserState": {
                "accounts": [
                    {
                        "id": credential_id,
                        "email": email,
                        "password": password,
                        "openai_password": password,
                        "two_factor_secret": twofa,
                    }
                ],
                "settings": {},
            },
        }
        data = self._request_json(
            "POST",
            "/api/v2/accounts/protocol-login-pipeline",
            payload,
            timeout=BRIDGE_REFRESH_TIMEOUT_SECS,
        )
        return self._extract_access_token(data, record, mode)

    def _apply_refreshed_token(
        self,
        record: dict[str, Any],
        token_info: dict[str, Any],
        *,
        mode: str,
        auto_create: bool,
    ) -> tuple[str, str]:
        token = token_info["access_token"]
        email = _clean(record.get("email"))
        updates: dict[str, Any] = {"access_token": token}
        if mode == "all":
            if token_info.get("refresh_token"):
                updates["refresh_token"] = token_info["refresh_token"]
            if token_info.get("id_token"):
                updates["id_token"] = token_info["id_token"]
            if token_info.get("account_id"):
                updates["account_id"] = token_info["account_id"]

        linked = credential_service.linked_accounts(record)
        existing = linked[0] if linked else None
        if existing is not None:
            current_token = _clean(existing.get("access_token"))
            if not current_token:
                raise AuthBridgeError("关联的原账号缺少 access_token，无法更新")
            updated = account_service.update_account(current_token, updates, quiet=True)
            if updated is None:
                raise AuthBridgeError("原账号更新失败：账号不存在或已被移除")
            return "updated", _clean(updated.get("management_id"))

        if not auto_create:
            return "skipped", ""

        payload: dict[str, Any] = {
            "access_token": token,
            "email": email,
            "status": "正常",
            "source_type": "codex" if mode == "all" else "web",
        }
        if token_info.get("refresh_token"):
            payload["refresh_token"] = token_info["refresh_token"]
        if token_info.get("id_token"):
            payload["id_token"] = token_info["id_token"]
        if token_info.get("account_id"):
            payload["account_id"] = token_info["account_id"]
        result = account_service.add_account_items([payload], return_items=False, restore=True)
        if int(result.get("added") or 0) > 0:
            account = account_service.get_account(token) or {}
            return "created", _clean(account.get("management_id"))

        linked_after = credential_service.linked_accounts(record)
        if linked_after:
            current_token = _clean(linked_after[0].get("access_token"))
            if current_token and current_token != token:
                updated = account_service.update_account(current_token, updates, quiet=True)
                if updated is not None:
                    return "updated", _clean(updated.get("management_id"))
        return "skipped", ""

    def _refresh_record(
        self,
        credential_id: str,
        *,
        mode: str,
        auto_create: bool,
    ) -> dict[str, Any]:
        started = time.monotonic()
        record = credential_service.get_record(credential_id)
        result: dict[str, Any] = {
            "id": credential_id,
            "email": _clean((record or {}).get("email")),
            "status": "failed",
            "message": "",
            "account_action": "",
            "account_id": "",
            "mode": mode,
            "at_expires_at": None,
            "at_expires_at_iso": None,
            "at_expires_in_seconds": None,
            "logs": [],
        }
        if record is None:
            result["message"] = "凭据不存在"
            return result
        if not self._claim_inflight(credential_id):
            result["status"] = "skipped"
            result["message"] = "该凭据正在刷新中"
            return result

        secrets = [
            _clean(record.get("password")),
            _clean(record.get("twofa")),
        ]
        failed = True
        logs: list[dict[str, Any]] = []
        try:
            token_info = self._call_bridge_login(record, mode)
            if isinstance(token_info.get("logs"), list):
                logs = token_info["logs"]
            secrets.extend([
                _clean(token_info.get("access_token")),
                _clean(token_info.get("refresh_token")),
                _clean(token_info.get("id_token")),
            ])
            action, account_id = self._apply_refreshed_token(
                record,
                token_info,
                mode=mode,
                auto_create=auto_create,
            )
            result["account_action"] = action
            result["account_id"] = account_id
            if action == "skipped":
                result["status"] = "skipped"
                result["message"] = "已获取新 AT，但原账号未入池且未开启自动创建，未写入原账号管理"
                failed = False
            else:
                result["status"] = "success"
                result["message"] = "原账号 access_token 已更新" if action == "updated" else "已创建原账号并写入新 access_token"
                failed = False
            projection = credential_service.get_credential(credential_id) or {}
            result["at_expires_at"] = projection.get("at_expires_at")
            result["at_expires_at_iso"] = projection.get("at_expires_at_iso")
            result["at_expires_in_seconds"] = projection.get("at_expires_in_seconds")
            result["account_id"] = result["account_id"] or _clean(projection.get("account_id"))
        except AuthBridgeError as exc:
            if isinstance(exc.logs, list):
                logs = exc.logs
            result["status"] = "failed"
            result["message"] = self._sanitize_message(exc, secrets)
        except Exception as exc:  # pragma: no cover - defensive boundary
            result["status"] = "failed"
            result["message"] = self._sanitize_message(f"刷新异常: {exc}", secrets)
        finally:
            result["logs"] = self._sanitize_logs(logs, secrets)
            self._set_failure_cooldown(credential_id, failed)
            self._release_inflight(credential_id)
            result["duration_ms"] = int((time.monotonic() - started) * 1000)
        return result

    def _refresh_ids(
        self,
        credential_ids: list[str],
        *,
        mode: str,
        auto_create: bool,
        concurrency: int,
        trigger: str,
    ) -> dict[str, Any]:
        started_at = _utc_now_iso()
        started_mono = time.monotonic()
        ids = list(dict.fromkeys(_clean(item) for item in credential_ids if _clean(item)))
        workers = max(1, min(int(concurrency or 1), len(ids) or 1))
        if workers == 1 or len(ids) <= 1:
            results = [
                self._refresh_record(credential_id, mode=mode, auto_create=auto_create)
                for credential_id in ids
            ]
        else:
            with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="auth-bridge-refresh") as executor:
                futures = [
                    executor.submit(
                        self._refresh_record,
                        credential_id,
                        mode=mode,
                        auto_create=auto_create,
                    )
                    for credential_id in ids
                ]
                results = [future.result() for future in futures]
        success = sum(1 for item in results if item.get("status") == "success")
        skipped = sum(1 for item in results if item.get("status") == "skipped")
        failed = sum(1 for item in results if item.get("status") == "failed")
        summary = {
            "ok": failed == 0,
            "trigger": trigger,
            "mode": mode,
            "auto_create": bool(auto_create),
            "concurrency": workers,
            "requested": len(ids),
            "success": success,
            "failed": failed,
            "skipped": skipped,
            "results": results,
            "started_at": started_at,
            "finished_at": _utc_now_iso(),
            "duration_ms": int((time.monotonic() - started_mono) * 1000),
        }
        logger.info({
            "event": "auth_bridge_refresh_finished",
            "trigger": trigger,
            "mode": mode,
            "requested": len(ids),
            "success": success,
            "failed": failed,
            "skipped": skipped,
            "duration_ms": summary["duration_ms"],
        })
        return summary

    def refresh_credentials(
        self,
        credential_ids: list[str],
        *,
        mode: str | None = None,
        auto_create: bool | None = None,
        concurrency: int | None = None,
        trigger: str = "manual",
    ) -> dict[str, Any]:
        ids = list(dict.fromkeys(_clean(item) for item in (credential_ids or []) if _clean(item)))
        if not ids:
            raise ValueError("请选择要刷新的凭据")
        settings = self.get_settings()
        resolved_mode = _clean(mode) or settings["mode"]
        if resolved_mode not in {"session", "all"}:
            raise ValueError("刷新模式只能是 session 或 all")
        resolved_auto_create = settings["auto_create"] if auto_create is None else bool(auto_create)
        resolved_concurrency = settings["concurrency"] if concurrency is None else int(concurrency)
        if resolved_concurrency < 1 or resolved_concurrency > 5:
            raise ValueError("并发数必须在 1 到 5 之间")
        status = self.bridge_status(refresh=True)
        if not status.get("ready"):
            message = _clean(status.get("error")) or f"gpt-auth-bridge 未就绪: {self.base_url}"
            raise AuthBridgeError(message)
        return self._refresh_ids(
            ids,
            mode=resolved_mode,
            auto_create=resolved_auto_create,
            concurrency=resolved_concurrency,
            trigger=trigger,
        )

    # ------------------------------------------------------------------ scheduler
    def _record_last_run(self, summary: dict[str, Any]) -> None:
        compact = dict(summary)
        results = compact.get("results")
        if isinstance(results, list):
            if len(results) > 100:
                compact["results_truncated"] = len(results) - 100
            stored_results = []
            for item in results[:100]:
                if isinstance(item, dict) and isinstance(item.get("logs"), list):
                    stored_results.append({**item, "logs": item["logs"][-100:]})
                else:
                    stored_results.append(item)
            compact["results"] = stored_results
        compact["recorded_at"] = _utc_now_iso()
        with self._state_lock:
            self._last_run = compact

    def run_scheduled_refresh(self, *, force: bool = False) -> dict[str, Any]:
        settings = self.get_settings()
        started_at = _utc_now_iso()
        if not settings["enabled"] and not force:
            summary = {
                "ok": True,
                "trigger": "scheduler",
                "status": "disabled",
                "message": "自动刷新已关闭",
                "requested": 0,
                "success": 0,
                "failed": 0,
                "skipped": 0,
                "results": [],
                "started_at": started_at,
                "finished_at": _utc_now_iso(),
            }
            self._record_last_run(summary)
            return summary

        status = self.bridge_status(refresh=True)
        if not status.get("ready"):
            summary = {
                "ok": False,
                "trigger": "scheduler",
                "status": "bridge_unavailable",
                "message": _clean(status.get("error")) or f"gpt-auth-bridge 未就绪: {self.base_url}",
                "requested": 0,
                "success": 0,
                "failed": 0,
                "skipped": 0,
                "results": [],
                "started_at": started_at,
                "finished_at": _utc_now_iso(),
            }
            self._record_last_run(summary)
            return summary

        threshold_seconds = int(settings["threshold_minutes"]) * 60
        now_mono = time.monotonic()
        with self._state_lock:
            inflight = set(self._inflight)
            cooldown = {
                key: until
                for key, until in self._failure_until.items()
                if until > now_mono
            }
            self._failure_until = cooldown
        due: list[tuple[int, str]] = []
        skipped_cooldown = 0
        for item in credential_service.list_all_projections():
            if item.get("pool_status") != "in_pool":
                continue
            account_projection = item.get("account") or {}
            access_status = _clean(account_projection.get("access_token_status"))
            remaining = item.get("at_expires_in_seconds")
            due_by_expiry = remaining is not None and int(remaining) <= threshold_seconds
            due_by_invalid = access_status == "invalid"
            if not due_by_expiry and not due_by_invalid:
                continue
            remaining_sort_key = int(remaining) if remaining is not None else -1
            credential_id = _clean(item.get("id"))
            if not credential_id:
                continue
            if credential_id in inflight:
                continue
            if credential_id in cooldown:
                skipped_cooldown += 1
                continue
            due.append((remaining_sort_key, credential_id))
        due.sort(key=lambda pair: pair[0])
        ids = [credential_id for _remaining, credential_id in due]
        if not ids:
            summary = {
                "ok": True,
                "trigger": "scheduler",
                "status": "no_due",
                "message": "没有 AT 即将到期、已过期或已失效的已入池凭据",
                "requested": 0,
                "success": 0,
                "failed": 0,
                "skipped": 0,
                "skipped_cooldown": skipped_cooldown,
                "results": [],
                "threshold_minutes": settings["threshold_minutes"],
                "started_at": started_at,
                "finished_at": _utc_now_iso(),
            }
            self._record_last_run(summary)
            return summary

        summary = self._refresh_ids(
            ids,
            mode=settings["mode"],
            auto_create=settings["auto_create"],
            concurrency=settings["concurrency"],
            trigger="scheduler",
        )
        summary["status"] = (
            "success" if summary["failed"] == 0
            else ("partial" if summary["success"] > 0 else "failed")
        )
        summary["skipped_cooldown"] = skipped_cooldown
        summary["threshold_minutes"] = settings["threshold_minutes"]
        summary["started_at"] = started_at
        self._record_last_run(summary)
        return summary

    def runtime_status(self, *, refresh_bridge: bool = False) -> dict[str, Any]:
        with self._state_lock:
            last_run = dict(self._last_run) if isinstance(self._last_run, dict) else None
            next_run_epoch = self._next_run_epoch
            thread = self._scheduler_thread
        return {
            "settings": self.get_settings(),
            "bridge": self.bridge_status(refresh=refresh_bridge),
            "scheduler": {
                "running": bool(thread is not None and thread.is_alive()),
                "next_run_at": _iso_from_epoch(next_run_epoch),
                "last_run": last_run,
            },
        }

    def _scheduler_interval_seconds(self, settings: dict[str, Any]) -> float:
        return max(60.0, float(settings["interval_minutes"]) * 60.0)

    def _scheduler_loop(self, stop_event: threading.Event) -> None:
        settings = self.get_settings()
        delay = min(SCHEDULER_INITIAL_DELAY_SECS, self._scheduler_interval_seconds(settings))
        next_run_mono = time.monotonic() + delay
        with self._state_lock:
            self._next_run_epoch = time.time() + delay
        while not stop_event.is_set():
            now_mono = time.monotonic()
            if now_mono >= next_run_mono:
                if stop_event.is_set():
                    break
                try:
                    if self.get_settings()["enabled"]:
                        self.run_scheduled_refresh()
                    else:
                        self._record_last_run({
                            "ok": True,
                            "trigger": "scheduler",
                            "status": "disabled",
                            "message": "自动刷新已关闭",
                            "requested": 0,
                            "success": 0,
                            "failed": 0,
                            "skipped": 0,
                            "results": [],
                            "started_at": _utc_now_iso(),
                            "finished_at": _utc_now_iso(),
                        })
                except Exception as exc:  # pragma: no cover - scheduler must survive
                    logger.error({
                        "event": "auth_bridge_refresh_scheduler_failed",
                        "error": _clean(exc)[:500],
                    })
                    self._record_last_run({
                        "ok": False,
                        "trigger": "scheduler",
                        "status": "failed",
                        "message": _clean(exc)[:500],
                        "requested": 0,
                        "success": 0,
                        "failed": 0,
                        "skipped": 0,
                        "results": [],
                        "started_at": _utc_now_iso(),
                        "finished_at": _utc_now_iso(),
                    })
                interval = self._scheduler_interval_seconds(self.get_settings())
                next_run_mono = time.monotonic() + interval
                with self._state_lock:
                    self._next_run_epoch = time.time() + interval
            remaining = max(0.05, next_run_mono - time.monotonic())
            stop_event.wait(min(1.0, remaining))

    def start_scheduler(self) -> None:
        with self._state_lock:
            if self._scheduler_thread is not None and self._scheduler_thread.is_alive():
                return
            stop_event = threading.Event()
            thread = threading.Thread(
                target=self._scheduler_loop,
                args=(stop_event,),
                name="auth-bridge-refresh-scheduler",
                daemon=True,
            )
            self._scheduler_stop = stop_event
            self._scheduler_thread = thread
            thread.start()

    def stop_scheduler(self) -> None:
        with self._state_lock:
            stop_event = self._scheduler_stop
            thread = self._scheduler_thread
        if stop_event is not None:
            stop_event.set()
        if thread is not None and thread.is_alive():
            thread.join(timeout=5.0)
        with self._state_lock:
            self._scheduler_stop = None
            self._scheduler_thread = None
            self._next_run_epoch = None


auth_bridge_service = AuthBridgeService()
