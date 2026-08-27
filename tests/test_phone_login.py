import pytest

from tenant_otp.phone_login import AccountState, LoginRejected, PhoneLoginService


class RecordingSender:
    def __init__(self) -> None:
        self.messages: list[tuple[str, str]] = []

    def send(self, phone: str, code: str) -> None:
        self.messages.append((phone, code))


def test_first_valid_otp_activates_invited_account_and_suspension_blocks_next_login() -> None:
    sender = RecordingSender()
    service = PhoneLoginService(sender, clock=lambda: 1_000.0, code_factory=lambda: "481516")
    service.onboard_tenant("acme", "Acme Analytics")
    account = service.invite_account("acme", "analyst-7", "+1 415 555 0134")

    assert service.send_code("acme", "+14155550134") == 300
    assert sender.messages == [("+14155550134", "481516")]

    session = service.verify_code("acme", "+1-415-555-0134", "481516")
    assert session.account_id == "analyst-7"
    assert account.state is AccountState.ACTIVE

    service.suspend_tenant("acme")
    with pytest.raises(LoginRejected, match="Tenant login is suspended"):
        service.send_code("acme", "+14155550134")

