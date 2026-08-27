from __future__ import annotations

import os
import time
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from .phone_login import LoginRejected, PhoneLoginService


class InfraiError(Exception):
    def __init__(self, code: str, detail: dict[str, Any], status_code: int) -> None:
        super().__init__(detail.get("message", code))
        self.code = code
        self.detail = detail
        self.status_code = status_code


class CaptchaClient:
    def __init__(self, api_key: str, transport: httpx.BaseTransport | None = None) -> None:
        self.client = httpx.Client(
            base_url="https://api.infrai.cc",
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=10.0,
            transport=transport,
        )

    def verify(self, widget_record_id: str, token: str, *, action: str) -> dict[str, Any]:
        payload = {
            "widget_record_id": widget_record_id,
            "token": token,
            "action": action,
            "score_threshold": 0.7,
        }
        for attempt in range(4):
            response = self.client.request(method="POST", url="/v1/captcha/verify", json=payload)
            try:
                envelope = response.json()
            except ValueError as exc:
                response.raise_for_status()
                raise RuntimeError("Infrai returned an unreadable response") from exc

            if not envelope.get("ok"):
                error = envelope.get("error") or {}
                if response.status_code == 429 and attempt < 3:
                    retry_after = response.headers.get("Retry-After")
                    delay = float(retry_after) if retry_after else 0.25 * (2**attempt)
                    time.sleep(delay)
                    continue
                raise InfraiError(
                    str(error.get("code", "request_rejected")), error, response.status_code
                )
            if response.status_code >= 500:
                response.raise_for_status()
            return dict(envelope.get("data") or {})
        raise RuntimeError("Retry budget exhausted")


class ConsoleCodeSender:
    def send(self, phone: str, code: str) -> None:
        print(f"OTP for {phone}: {code}")


class TenantOnboardRequest(BaseModel):
    tenant_id: str = Field(min_length=2, max_length=64)
    name: str = Field(min_length=1, max_length=120)


class AccountInviteRequest(BaseModel):
    account_id: str = Field(min_length=2, max_length=64)
    phone: str


class SendCodeRequest(BaseModel):
    tenant_id: str
    phone: str
    widget_record_id: str
    captcha_token: str


class VerifyCodeRequest(BaseModel):
    tenant_id: str
    phone: str
    code: str = Field(pattern=r"^\d{6}$")


def create_app(*, service: PhoneLoginService | None = None, captcha: CaptchaClient | None = None) -> FastAPI:
    login = service or PhoneLoginService(ConsoleCodeSender())
    captcha_client = captcha or CaptchaClient(os.environ["INFRAI_API_KEY"])
    app = FastAPI(title="Tenant phone OTP")

    @app.exception_handler(LoginRejected)
    async def handle_login_rejected(_request: Any, exc: LoginRejected) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content={"detail": {"code": exc.code, "message": str(exc)}},
        )

    @app.post("/tenants", status_code=status.HTTP_201_CREATED)
    def onboard(body: TenantOnboardRequest) -> dict[str, str]:
        tenant = login.onboard_tenant(body.tenant_id, body.name)
        return {"tenant_id": tenant.tenant_id, "state": tenant.state.value}

    @app.post("/tenants/{tenant_id}/accounts", status_code=status.HTTP_201_CREATED)
    def invite(tenant_id: str, body: AccountInviteRequest) -> dict[str, str]:
        account = login.invite_account(tenant_id, body.account_id, body.phone)
        return {"account_id": account.account_id, "state": account.state.value}

    @app.post("/login/code")
    def send_code(body: SendCodeRequest) -> dict[str, int | str]:
        try:
            captcha_client.verify(
                body.widget_record_id, body.captcha_token, action="phone_login"
            )
        except InfraiError as exc:
            raise HTTPException(
                status_code=exc.status_code if 400 <= exc.status_code < 500 else 502,
                detail={"code": exc.code, "message": str(exc)},
            ) from exc
        expires_in = login.send_code(body.tenant_id, body.phone)
        return {"status": "code_sent", "expires_in": expires_in}

    @app.post("/login/verify")
    def verify_code(body: VerifyCodeRequest) -> dict[str, str]:
        session = login.verify_code(body.tenant_id, body.phone, body.code)
        return {
            "session_id": session.session_id,
            "tenant_id": session.tenant_id,
            "account_id": session.account_id,
        }

    @app.post("/admin/tenants/{tenant_id}/suspend")
    def suspend_tenant(tenant_id: str) -> dict[str, str]:
        login.suspend_tenant(tenant_id)
        return {"tenant_id": tenant_id, "state": "suspended"}

    return app


app = create_app()
