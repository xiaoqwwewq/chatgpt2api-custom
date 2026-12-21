from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Header, HTTPException, Query, Response
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from api.support import require_admin
from services.auth_bridge_service import AuthBridgeError, auth_bridge_service
from services.credential_service import (
    CredentialConflictError,
    credential_service,
)


PoolStatusFilter = Literal["all", "in_pool", "not_in_pool"]
AccountStatusFilter = Literal["all", "normal", "limited", "abnormal", "disabled"]
ExpiryFilter = Literal["all", "expired", "within"]
DeleteMode = Literal["record", "pool", "both"]
ExportScope = Literal["filtered", "selected", "all"]
ExportVariant = Literal["credentials", "full"]
DuplicateAction = Literal["skip", "update"]


class CredentialCreateRequest(BaseModel):
    email: str = Field(min_length=1, max_length=320)
    password: str = Field(default="", max_length=4096)
    twofa: str = Field(default="", max_length=1024)
    notes: str = Field(default="", max_length=2000)
    account_id: str = Field(default="", max_length=256)


class CredentialUpdateRequest(BaseModel):
    email: str | None = None
    password: str | None = None
    twofa: str | None = None
    notes: str | None = None
    account_id: str | None = None


class CredentialDeleteRequest(BaseModel):
    ids: list[str] = Field(default_factory=list)
    mode: DeleteMode = "record"


class CredentialImportRequest(BaseModel):
    content: str = ""
    filename: str = ""
    duplicate_action: DuplicateAction = "skip"
    account_action: DuplicateAction = "skip"


class CredentialExportRequest(BaseModel):
    scope: ExportScope = "filtered"
    ids: list[str] = Field(default_factory=list)
    variant: ExportVariant = "credentials"
    keyword: str = ""
    pool_status: PoolStatusFilter = "all"
    status: AccountStatusFilter = "all"
    at_expiry: ExpiryFilter = "all"
    at_expiry_minutes: int = Field(default=0, ge=0, le=5256000)


class CredentialRefreshRequest(BaseModel):
    ids: list[str] = Field(default_factory=list)
    scope: ExportScope = "selected"
    mode: Literal["session", "all"] | None = None
    auto_create: bool | None = None
    concurrency: int | None = Field(default=None, ge=1, le=5)
    keyword: str = ""
    pool_status: PoolStatusFilter = "all"
    status: AccountStatusFilter = "all"
    at_expiry: ExpiryFilter = "all"
    at_expiry_minutes: int = Field(default=0, ge=0, le=5256000)


class CredentialSingleRefreshRequest(BaseModel):
    mode: Literal["session", "all"] | None = None
    auto_create: bool | None = None


class CredentialRefreshSettingsRequest(BaseModel):
    enabled: bool | None = None
    interval_minutes: int | None = Field(default=None, ge=1, le=10080)
    threshold_minutes: int | None = Field(default=None, ge=1, le=43200)
    concurrency: int | None = Field(default=None, ge=1, le=5)
    auto_create: bool | None = None
    mode: Literal["session", "all"] | None = None


def _raise_http_error(exc: Exception) -> None:
    if isinstance(exc, CredentialConflictError):
        raise HTTPException(status_code=409, detail={"error": str(exc)}) from exc
    if isinstance(exc, ValueError):
        raise HTTPException(status_code=400, detail={"error": str(exc)}) from exc
    raise exc


def create_router() -> APIRouter:
    router = APIRouter()

    @router.get("/api/credentials")
    async def list_credentials(
        response: Response,
        page: int = Query(default=1, ge=1),
        page_size: int = Query(default=50, ge=1, le=500),
        keyword: str = "",
        pool_status: PoolStatusFilter = "all",
        status: AccountStatusFilter = "all",
        at_expiry: ExpiryFilter = "all",
        at_expiry_minutes: int = Query(default=0, ge=0, le=5256000),
        authorization: str | None = Header(default=None),
    ):
        require_admin(authorization)
        if at_expiry == "within" and at_expiry_minutes <= 0:
            raise HTTPException(status_code=400, detail={"error": "请提供有效的即将到期时间"})
        response.headers["Cache-Control"] = "no-store"
        return await run_in_threadpool(
            credential_service.list_credentials,
            page=page,
            page_size=page_size,
            keyword=keyword,
            pool_status=pool_status,
            status=status,
            at_expiry=at_expiry,
            at_expiry_minutes=at_expiry_minutes,
        )

    @router.get("/api/credentials/lookup")
    async def lookup_credential_by_email(
        response: Response,
        email: str = Query(default=""),
        authorization: str | None = Header(default=None),
    ):
        require_admin(authorization)
        response.headers["Cache-Control"] = "no-store"
        item = await run_in_threadpool(credential_service.lookup_by_email, email)
        if item is None:
            raise HTTPException(status_code=404, detail={"error": "凭据不存在"})
        return {"item": item}

    @router.post("/api/credentials/import")
    async def import_credentials(
        body: CredentialImportRequest,
        authorization: str | None = Header(default=None),
    ):
        require_admin(authorization)
        try:
            return await run_in_threadpool(
                credential_service.import_credentials,
                content=body.content,
                duplicate_action=body.duplicate_action,
                account_action=body.account_action,
                filename=body.filename,
            )
        except Exception as exc:
            _raise_http_error(exc)

    @router.post("/api/credentials/export")
    async def export_credentials(
        body: CredentialExportRequest,
        authorization: str | None = Header(default=None),
    ):
        require_admin(authorization)
        if body.scope == "selected" and not body.ids:
            raise HTTPException(status_code=400, detail={"error": "请选择要导出的凭据"})
        try:
            result = await run_in_threadpool(
                credential_service.export_credentials,
                scope=body.scope,
                credential_ids=body.ids,
                variant=body.variant,
                keyword=body.keyword,
                pool_status=body.pool_status,
                status=body.status,
                at_expiry=body.at_expiry,
                at_expiry_minutes=body.at_expiry_minutes,
            )
        except Exception as exc:
            _raise_http_error(exc)
        headers: dict[str, str] = {
            "Content-Disposition": f'attachment; filename="{result["filename"]}"',
            "X-Export-Requested": str(result["requested"]),
            "X-Exported": str(result["exported"]),
            "X-Skipped": str(result["skipped"]),
            "Cache-Control": "no-store",
        }
        return Response(
            content=result["content"],
            media_type=result["media_type"],
            headers=headers,
        )

    @router.post("/api/credentials/delete")
    async def delete_credentials(
        body: CredentialDeleteRequest,
        authorization: str | None = Header(default=None),
    ):
        require_admin(authorization)
        try:
            return await run_in_threadpool(
                credential_service.delete_credentials,
                body.ids,
                body.mode,
            )
        except Exception as exc:
            _raise_http_error(exc)

    @router.get("/api/credentials/refresh-settings")
    async def get_refresh_settings(authorization: str | None = Header(default=None)):
        require_admin(authorization)
        return await run_in_threadpool(auth_bridge_service.runtime_status, refresh_bridge=False)

    @router.post("/api/credentials/refresh-settings")
    async def update_refresh_settings(
        body: CredentialRefreshSettingsRequest,
        authorization: str | None = Header(default=None),
    ):
        require_admin(authorization)
        patch = body.model_dump(exclude_none=True)
        if not patch:
            raise HTTPException(status_code=400, detail={"error": "没有可更新的设置"})
        try:
            await run_in_threadpool(auth_bridge_service.update_settings, patch)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail={"error": str(exc)}) from exc
        return await run_in_threadpool(auth_bridge_service.runtime_status, refresh_bridge=False)

    @router.get("/api/credentials/bridge/status")
    async def get_bridge_status(authorization: str | None = Header(default=None)):
        require_admin(authorization)
        return await run_in_threadpool(auth_bridge_service.runtime_status, refresh_bridge=True)

    @router.post("/api/credentials/refresh-at")
    async def refresh_credentials_batch(
        body: CredentialRefreshRequest,
        authorization: str | None = Header(default=None),
    ):
        require_admin(authorization)
        if body.at_expiry == "within" and body.at_expiry_minutes <= 0:
            raise HTTPException(status_code=400, detail={"error": "请提供有效的即将到期时间"})
        try:
            ids = await run_in_threadpool(
                credential_service.resolve_credential_ids,
                scope=body.scope,
                credential_ids=body.ids,
                keyword=body.keyword,
                pool_status=body.pool_status,
                status=body.status,
                at_expiry=body.at_expiry,
                at_expiry_minutes=body.at_expiry_minutes,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail={"error": str(exc)}) from exc
        if not ids:
            raise HTTPException(status_code=400, detail={"error": "没有符合条件或已选择的凭据"})
        try:
            return await run_in_threadpool(
                auth_bridge_service.refresh_credentials,
                ids,
                mode=body.mode,
                auto_create=body.auto_create,
                concurrency=body.concurrency,
                trigger="manual",
            )
        except AuthBridgeError as exc:
            raise HTTPException(status_code=503, detail={"error": str(exc)}) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail={"error": str(exc)}) from exc

    @router.post("/api/credentials/refresh-scheduler/run")
    async def run_refresh_scheduler(
        force: bool = Query(default=True),
        authorization: str | None = Header(default=None),
    ):
        require_admin(authorization)
        try:
            return await run_in_threadpool(auth_bridge_service.run_scheduled_refresh, force=force)
        except Exception as exc:
            raise HTTPException(status_code=500, detail={"error": f"自动刷新执行失败: {exc}"}) from exc

    @router.post("/api/credentials/{credential_id}/refresh-at")
    async def refresh_credential(
        credential_id: str,
        body: CredentialSingleRefreshRequest | None = None,
        authorization: str | None = Header(default=None),
    ):
        require_admin(authorization)
        item = await run_in_threadpool(credential_service.get_record, credential_id)
        if item is None:
            raise HTTPException(status_code=404, detail={"error": "凭据不存在"})
        options = body or CredentialSingleRefreshRequest()
        try:
            result = await run_in_threadpool(
                auth_bridge_service.refresh_credentials,
                [credential_id],
                mode=options.mode,
                auto_create=options.auto_create,
                concurrency=1,
                trigger="manual",
            )
        except AuthBridgeError as exc:
            raise HTTPException(status_code=503, detail={"error": str(exc)}) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail={"error": str(exc)}) from exc
        results = result.get("results") or []
        return {"item": results[0] if results else None, "summary": {key: value for key, value in result.items() if key != "results"}}

    @router.post("/api/credentials")
    async def create_credential(
        body: CredentialCreateRequest,
        authorization: str | None = Header(default=None),
    ):
        require_admin(authorization)
        try:
            item = await run_in_threadpool(
                credential_service.create_credential,
                email=body.email,
                password=body.password,
                twofa=body.twofa,
                notes=body.notes,
                account_id=body.account_id,
            )
        except Exception as exc:
            _raise_http_error(exc)
        return {"item": item}

    @router.get("/api/credentials/{credential_id}")
    async def get_credential(
        credential_id: str,
        response: Response,
        authorization: str | None = Header(default=None),
    ):
        require_admin(authorization)
        response.headers["Cache-Control"] = "no-store"
        item = await run_in_threadpool(credential_service.get_credential, credential_id)
        if item is None:
            raise HTTPException(status_code=404, detail={"error": "凭据不存在"})
        return {"item": item}

    @router.post("/api/credentials/{credential_id}")
    async def update_credential(
        credential_id: str,
        body: CredentialUpdateRequest,
        authorization: str | None = Header(default=None),
    ):
        require_admin(authorization)
        updates = body.model_dump(exclude_none=True, exclude_unset=True)
        if not updates:
            raise HTTPException(status_code=400, detail={"error": "没有可更新的字段"})
        try:
            item = await run_in_threadpool(
                credential_service.update_credential,
                credential_id,
                updates,
            )
        except Exception as exc:
            _raise_http_error(exc)
        if item is None:
            raise HTTPException(status_code=404, detail={"error": "凭据不存在"})
        return {"item": item}

    @router.delete("/api/credentials/{credential_id}")
    async def delete_credential(
        credential_id: str,
        authorization: str | None = Header(default=None),
    ):
        require_admin(authorization)
        try:
            result = await run_in_threadpool(
                credential_service.delete_credentials,
                [credential_id],
                "record",
            )
        except Exception as exc:
            _raise_http_error(exc)
        if result["records_deleted"] <= 0:
            raise HTTPException(status_code=404, detail={"error": "凭据不存在"})
        return result

    return router
