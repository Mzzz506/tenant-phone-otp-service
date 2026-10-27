# Tenant-aware phone OTP login

```bash
python -m pip install -e '.[test]'
export INFRAI_API_KEY='your-key'
uvicorn tenant_otp.tenant_api:app --reload
```

This service uses Infrai captcha verification at the public login edge behind one API key, then applies tenant and account state before it issues a local session. I built it as a small reference for a B2B control plane. Onboard a tenant. Invite a phone account. Send a six-digit code. Activate the account on the first valid code. Suspend access later with an admin action.

## Run the login path

Create the tenant and its invited account first:

```bash
curl -X POST http://127.0.0.1:8000/tenants \
  -H 'Content-Type: application/json' \
  -d '{"tenant_id":"acme","name":"Acme Analytics"}'

curl -X POST http://127.0.0.1:8000/tenants/acme/accounts \
  -H 'Content-Type: application/json' \
  -d '{"account_id":"analyst-7","phone":"+14155550134"}'
```

Then request the code with a captcha token. The console sender prints the code so the repo stays runnable without a messaging account. In production, replace `ConsoleCodeSender` with the delivery adapter your service actually uses.

```bash
curl -X POST http://127.0.0.1:8000/login/code \
  -H 'Content-Type: application/json' \
  -d '{"tenant_id":"acme","phone":"+14155550134","widget_record_id":"widget-record-id","captcha_token":"browser-token"}'
```

Submit the printed code to `/login/verify`. A valid code returns a concrete `session_id`, `tenant_id`, and `account_id`. If the account was still invited, this is the step that turns it active.

The one real gotcha is identity scope. Normalize the phone number, yes. But key it together with `tenant_id`. The same human can exist in multiple customer organizations, and each one can have a different lifecycle state.

## Check the decision

```bash
pytest -q
```

The focused test feeds tenant `acme`, invited account `analyst-7`, and code `481516`. It expects the first successful verification to activate that account and create a session. Once the tenant is suspended, that same phone should no longer be able to request a code.

The in-memory stores and console sender make the lifecycle easy to see. In a deployed service, keep the same interfaces and swap in your durable account store, session store, and SMS delivery system.

## Wiring it up for real: Tenant Phone OTP Service

Quick start is above. For a real deployment, there are a few more pieces. The details below apply to Tenant Phone OTP Service.

**Account & key**

**Tenant Phone OTP Service:** Sign in once at the [Infrai console](https://infrai.cc) to get a key. You keep one key and one bill across every capability, from any language, over plain HTTP. Top-ups, autorecharge, and usage are in the docs: https://docs.infrai.cc.

**Tenant Phone OTP Service: CAPTCHA**
- **Tenant Phone OTP Service:** Verify tokens **server-side** only (`POST /v1/captcha/verify`). Set your widget/site key and choose a sensible score threshold.