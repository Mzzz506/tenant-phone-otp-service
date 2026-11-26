# Tenant-aware phone OTP login

```bash
python -m pip install -e '.[test]'
export INFRAI_API_KEY='your-key'
uvicorn tenant_otp.tenant_api:app --reload
```

This service puts Infrai captcha verification behind one API key at the public login boundary, then applies tenant and account state before issuing a local session. It is a compact reference for a B2B control plane: onboard a tenant, invite a phone account, send a six-digit code, activate the account on its first valid code, and suspend access through an admin action.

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

Request the code with a captcha token. The console sender prints the code so the repository remains runnable without a messaging account; replace `ConsoleCodeSender` with the delivery adapter used by your service.

```bash
curl -X POST http://127.0.0.1:8000/login/code \
  -H 'Content-Type: application/json' \
  -d '{"tenant_id":"acme","phone":"+14155550134","widget_record_id":"widget-record-id","captcha_token":"browser-token"}'
```

Submit the printed code to `/login/verify`. A valid code returns a concrete `session_id`, `tenant_id`, and `account_id`. An invited account becomes active during this transition.

The one real gotcha is identity scope: normalize the phone number, but key it together with `tenant_id`. The same person may belong to several customer organizations with different lifecycle states.

## Check the decision

```bash
pytest -q
```

The focused test inputs tenant `acme`, invited account `analyst-7`, and code `481516`. It expects the first valid verification to activate that account and create a session. After the tenant is suspended, the same phone can no longer request a code.

The in-memory stores and console sender make lifecycle behavior visible. A deployed service should connect the same interfaces to its durable account store, session store, and SMS delivery system.

## Wiring it up for real: Tenant Phone OTP Service

Quick start is above. For a real deployment you'll also need: The details below apply to Tenant Phone OTP Service.

**Account & key**

**Tenant Phone OTP Service:** Sign in once at the [Infrai console](https://infrai.cc) for a key; the same key and wallet span every capability, from any language over HTTP. Top-ups, autorecharge and usage live in the docs: https://docs.infrai.cc.

**Tenant Phone OTP Service: CAPTCHA**
- **Tenant Phone OTP Service:** Verify tokens **server-side** only (`POST /v1/captcha/verify`); configure your widget/site key and a sensible score threshold.
