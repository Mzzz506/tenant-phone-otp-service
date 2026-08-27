from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from dataclasses import dataclass
from enum import StrEnum
from typing import Callable, Protocol


class TenantState(StrEnum):
    ACTIVE = "active"
    SUSPENDED = "suspended"


class AccountState(StrEnum):
    INVITED = "invited"
    ACTIVE = "active"
    SUSPENDED = "suspended"


class LoginRejected(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class CodeSender(Protocol):
    def send(self, phone: str, code: str) -> None:
        """Deliver a code to a normalized phone number."""


@dataclass
class Tenant:
    tenant_id: str
    name: str
    state: TenantState = TenantState.ACTIVE


@dataclass
class Account:
    account_id: str
    tenant_id: str
    phone: str
    state: AccountState = AccountState.INVITED


@dataclass
class PendingCode:
    digest: str
    expires_at: float
    attempts_left: int


@dataclass(frozen=True)
class LoginSession:
    session_id: str
    tenant_id: str
    account_id: str


class PhoneLoginService:
    def __init__(
        self,
        sender: CodeSender,
        *,
        clock: Callable[[], float] = time.time,
        code_factory: Callable[[], str] | None = None,
    ) -> None:
        self.sender = sender
        self.clock = clock
        self.code_factory = code_factory or (lambda: f"{secrets.randbelow(1_000_000):06d}")
        self.tenants: dict[str, Tenant] = {}
        self.accounts: dict[tuple[str, str], Account] = {}
        self.pending: dict[tuple[str, str], PendingCode] = {}

    def onboard_tenant(self, tenant_id: str, name: str) -> Tenant:
        tenant = Tenant(tenant_id=tenant_id, name=name)
        self.tenants[tenant_id] = tenant
        return tenant

    def invite_account(self, tenant_id: str, account_id: str, phone: str) -> Account:
        self._active_tenant(tenant_id)
        normalized = normalize_phone(phone)
        account = Account(account_id=account_id, tenant_id=tenant_id, phone=normalized)
        self.accounts[(tenant_id, normalized)] = account
        return account

    def send_code(self, tenant_id: str, phone: str) -> int:
        account = self._login_account(tenant_id, phone)
        code = self.code_factory()
        self.pending[(tenant_id, account.phone)] = PendingCode(
            digest=_digest(code), expires_at=self.clock() + 300, attempts_left=5
        )
        self.sender.send(account.phone, code)
        return 300

    def verify_code(self, tenant_id: str, phone: str, code: str) -> LoginSession:
        account = self._login_account(tenant_id, phone)
        key = (tenant_id, account.phone)
        pending = self.pending.get(key)
        if pending is None or pending.expires_at <= self.clock():
            self.pending.pop(key, None)
            raise LoginRejected("code_expired", "Request a new verification code")
        if pending.attempts_left <= 0:
            raise LoginRejected("attempts_exhausted", "Request a new verification code")
        if not hmac.compare_digest(pending.digest, _digest(code)):
            pending.attempts_left -= 1
            raise LoginRejected("code_invalid", "Verification code did not match")

        self.pending.pop(key, None)
        if account.state is AccountState.INVITED:
            account.state = AccountState.ACTIVE
        return LoginSession(
            session_id=secrets.token_urlsafe(24),
            tenant_id=tenant_id,
            account_id=account.account_id,
        )

    def suspend_tenant(self, tenant_id: str) -> None:
        tenant = self.tenants.get(tenant_id)
        if tenant is None:
            raise LoginRejected("tenant_unknown", "Tenant was not found")
        tenant.state = TenantState.SUSPENDED

    def suspend_account(self, tenant_id: str, phone: str) -> None:
        account = self._login_account(tenant_id, phone)
        account.state = AccountState.SUSPENDED
        self.pending.pop((tenant_id, account.phone), None)

    def _active_tenant(self, tenant_id: str) -> Tenant:
        tenant = self.tenants.get(tenant_id)
        if tenant is None:
            raise LoginRejected("tenant_unknown", "Tenant was not found")
        if tenant.state is not TenantState.ACTIVE:
            raise LoginRejected("tenant_suspended", "Tenant login is suspended")
        return tenant

    def _login_account(self, tenant_id: str, phone: str) -> Account:
        self._active_tenant(tenant_id)
        account = self.accounts.get((tenant_id, normalize_phone(phone)))
        if account is None:
            raise LoginRejected("account_unknown", "Account was not found")
        if account.state is AccountState.SUSPENDED:
            raise LoginRejected("account_suspended", "Account login is suspended")
        return account


def normalize_phone(phone: str) -> str:
    cleaned = phone.replace(" ", "").replace("-", "").replace("(", "").replace(")", "")
    if not cleaned.startswith("+") or not cleaned[1:].isdigit() or not 8 <= len(cleaned[1:]) <= 15:
        raise LoginRejected("phone_invalid", "Use an E.164 phone number")
    return cleaned


def _digest(code: str) -> str:
    return hashlib.sha256(code.encode("ascii")).hexdigest()

