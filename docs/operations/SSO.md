# Single sign-on with MFA (AUD-038)

Status, 28 November 2026: **done locally (code and tests), not deployed.**
No real identity provider (IdP) was contacted. Every test signs its own ID
tokens with a locally generated RSA key. Local email and password sign-in
keeps working next to single sign-on (SSO).

## How it works

```
browser --GET /api/auth/oidc/start?from=/dashboard/x--> BFF (Next.js)
   BFF: discovery (cached), new state + nonce + PKCE verifier in a signed cookie
browser <--303 to the IdP authorization endpoint (code, S256 challenge, nonce)--
browser --sign-in + MFA at the IdP-->  IdP
browser <--303 /api/auth/oidc/callback?code&state-- IdP
   BFF: state == cookie state? code -> token endpoint (PKCE verifier, client secret)
   BFF --POST /api/v1/auth/oidc/exchange {id_token, nonce}--> API
   API: verify ID token, find the linked account, issue the usual session JWT
browser <--303 /dashboard/x + the same httpOnly session cookie as password login--
```

* The browser never sees an IdP token or the API token. The ID token goes
  from the IdP to the BFF (back channel) and from the BFF to the API.
* The BFF never trusts the ID token itself. The API verifies it
  (`backend/app/security/oidc.py`) and decides who the user is.
* Accounts are never created by SSO. An administrator creates the MediFlow
  account (AUD-006) and the IdP account with the same email address.

## Identity provider setup (Amazon Cognito, `deploy/terraform/modules/cognito`)

The Terraform module already describes a suitable pool:

| Module setting | Why it matters here |
| --- | --- |
| `mfa_configuration = "ON"`, TOTP enabled | MFA on every sign-in of a pool user. This is what makes `OIDC_REQUIRE_MFA=false` acceptable with Cognito (see [MFA](#the-mfa-claim)). |
| `allow_admin_create_user_only = true` | No self sign-up, matching the admin-only MediFlow accounts. |
| `username_attributes = ["email"]`, `auto_verified_attributes = ["email"]`, email change needs verification | The API links accounts by a **verified** email and refuses `email_verified: false`. |
| App client `bff`: `generate_secret = true`, `allowed_oauth_flows = ["code"]`, scopes include `openid` and `email` | The BFF is a confidential client using the Authorization Code flow with PKCE and scope `openid email`. |
| `callback_urls` | Must contain the BFF callback, `https://<public host>/api/auth/oidc/callback`. |
| `id_token_validity = 30` minutes | The API refuses an ID token after its `exp` (plus clock skew), and accepts each ID token once. |

**Open item:** `deploy/terraform/environments/staging/main.tf` still registers
the planned path `${local.public_origin}/api/auth/callback`. Change it to
`${local.public_origin}/api/auth/oidc/callback` before deploying (not changed
by this work).

Values to take from the Terraform outputs:

| Output | Goes to |
| --- | --- |
| `cognito_issuer_url` (`https://cognito-idp.<region>.amazonaws.com/<pool id>`) | API `OIDC_ISSUER` and BFF `OIDC_ISSUER` |
| `cognito_bff_client_id` | API `OIDC_CLIENT_ID` and BFF `OIDC_CLIENT_ID` |
| `bff_client_secret` (module output, sensitive) | BFF `OIDC_CLIENT_SECRET`, through Secrets Manager |

For each user: create the Cognito user with the same email as the MediFlow
account, mark the email verified, and let the user enrol a TOTP app at the
first sign-in.

Any other OpenID Connect provider works the same way when it publishes
`/.well-known/openid-configuration`, signs ID tokens with RS256 (or another
configured asymmetric algorithm) and supports the code flow with PKCE S256.

## Configuration

### API (`backend/`)

| Variable | Default | Meaning |
| --- | --- | --- |
| `OIDC_ENABLED` | `false` | Turns `POST /api/v1/auth/oidc/exchange` on. While off it answers 404, exactly like an unknown route. |
| `OIDC_ISSUER` | none | Required when enabled. Must equal the ID token's `iss` exactly (no trailing slash for Cognito). `https`, or `http` only for a loopback development IdP. |
| `OIDC_CLIENT_ID` | none | Required when enabled. Must be in the token's `aud`; `azp`, when present, must equal it (and is required when `aud` has several entries). |
| `OIDC_JWKS_URL` | `<issuer>/.well-known/jwks.json` | Where the signing keys are fetched (`https` only). The default is Cognito's layout. |
| `OIDC_ALLOWED_ALGORITHMS` | `["RS256"]` | JSON list. Only RS256/384/512 and ES256/384/512 are accepted; `none` and `HS*` are refused before any key lookup. |
| `OIDC_REQUIRE_MFA` | `true` | Require an `amr` value from `OIDC_MFA_AMR_VALUES`. See [MFA](#the-mfa-claim). |
| `OIDC_MFA_AMR_VALUES` | `["mfa","otp","hwk","swk","sms","totp"]` | JSON list of `amr` values (RFC 8176) that count as a second factor. |
| `OIDC_CLOCK_SKEW_SECONDS` | `60` | Tolerance for `exp`, `iat` and `nbf`. |

The settings validator refuses `OIDC_ENABLED=true` without issuer and client
id, and any symmetric algorithm. An unsafe JWKS URL (plain `http` to a remote
host) makes the endpoint answer 503 `sso_unavailable` and is logged as
`auth.oidc.configuration_invalid`. The JWK set is cached for 5 minutes and
fetched with a 5 second timeout. An unknown `kid` triggers one refetch, so key
rotation needs no restart. If the keys cannot be fetched, the endpoint answers
503 `sso_unavailable` (`auth.oidc.keys_unavailable` in the log).

The migration `b8d3e6f1a7c4` adds `users.oidc_issuer` and `users.oidc_subject`.
Run `alembic upgrade head` (owner credentials, `MIGRATION_DATABASE_URL`) before
starting this API version. The API refuses to start on an older schema.

### BFF (`frontend/`)

Server-side environment only, never `NEXT_PUBLIC_*` (see `frontend/.env.example`):

| Variable | Meaning |
| --- | --- |
| `OIDC_ISSUER` | Same issuer as the API. The BFF fetches `<issuer>/.well-known/openid-configuration` server-side and caches it for an hour. The document must name exactly this issuer, use `https` endpoints, and must not rule out the code flow or S256. |
| `OIDC_CLIENT_ID` | Same client id as the API. |
| `OIDC_CLIENT_SECRET` | Optional. Sent with HTTP Basic (or `client_secret_post` if that is all the IdP supports). Cognito's BFF client has a secret. |
| `OIDC_REDIRECT_URI` | Absolute URL of `/api/auth/oidc/callback`, registered at the IdP. It must be on the origin users open MediFlow on: the flow cookie is host-only, so a callback on another host name (even `localhost` versus `127.0.0.1`) is refused as a state mismatch. |
| `OIDC_STATE_SECRET` | At least 32 random characters. Signs the flow cookie (HMAC-SHA256). |

"Sign in with single sign-on" appears on the login page only when all of the
required BFF values are set and valid. The page decides this on the server.

### Security properties

* **State, nonce, PKCE.** The start route generates all three (32 random
  bytes each) and keeps them in one cookie, `mediflow_oidc_flow`: httpOnly,
  `SameSite=Lax`, `Secure` in production, `Path=/api/auth/oidc`, 10 minutes,
  HMAC-signed. The callback refuses a missing, forged, expired or mismatched
  cookie (login CSRF) and clears it whatever the outcome. Only the S256
  challenge of the verifier leaves the server.
* **Nonce check.** The BFF sends the nonce from its cookie with the ID token.
  The API compares it with the token's `nonce` in constant time, so an ID
  token from another sign-in attempt is refused.
* **Single use.** The API records the SHA-256 fingerprint of every accepted
  ID token in `revoked_access_tokens` until the token expires, so a captured
  ID token cannot be replayed directly against the API. The maintenance job
  purges expired rows.
* **Rate limit.** The exchange is charged to the same per-client login bucket
  as password login (`TRAFFIC_LOGIN_PER_MINUTE`, AUD-009). Over the limit:
  429 with `Retry-After`. The BFF forwards the browser's `X-Forwarded-For` as
  for password login.
* **Redirects.** `from` is kept only as a same-origin application path
  (`frontend/lib/oidc/return-path.ts`); anything else goes to `/dashboard`.
  It is validated when the flow starts and again in the callback. Same-origin
  redirects use a relative `Location`, so a spoofed `Host` header cannot
  redirect elsewhere. Calls to the IdP never follow redirects.
* **No token content in errors.** Every refused exchange is the same 401
  `invalid_credentials`, "Single sign-on could not be completed.". The reason
  is logged as a fixed code (`auth.oidc.refused`, `error_code` such as
  `mfa`, `nonce`, `expired`, `unknown_account`), never a claim value.
  Validation errors never echo `id_token`. The login page shows one generic
  message for every failure.
* **CSP.** No change was needed. The login page links to the start route with
  a plain `<a>`: a top-level navigation to the IdP is not restricted by the
  policy, whereas a `<form>` would be blocked by `form-action 'self'` when it
  redirects off-site. The IdP's redirect back is a top-level GET, which the
  Origin check in `frontend/proxy.ts` allows (safe method), and the
  `SameSite=Lax` flow cookie is sent with it.

## The MFA claim

With `OIDC_REQUIRE_MFA=true` (the default), the ID token's `amr` must contain
one of `OIDC_MFA_AMR_VALUES`. A token without `amr` is refused with 401.

**Amazon Cognito ID tokens do not carry `amr`.** Cognito enforces MFA itself
when the pool has `mfa_configuration = "ON"`, as the Terraform module sets.
`OIDC_REQUIRE_MFA=false` is acceptable **only** with such an enforcing pool,
and only for the pool's own users. It moves the MFA guarantee from the token
to the IdP configuration, so:

* keep `mfa_configuration = "ON"` and never switch the pool to `OPTIONAL` or `OFF`;
* Cognito does not add a factor after a federated sign-in (SAML or OIDC
  providers added to the pool). If federation is added, MFA must be enforced
  at that upstream IdP, or `OIDC_REQUIRE_MFA` must stay `true` with an IdP
  that issues `amr`.

## How accounts are linked

1. The API looks for the user whose `oidc_issuer` and `oidc_subject` equal the
   token's `iss` and `sub`. Once linked, the user is always found this way,
   even after the email changes at the IdP or in MediFlow.
2. Without a link, on the first SSO sign-in, it looks for the account whose
   email equals the token's verified `email`, ignoring case, and links it by
   writing `oidc_issuer` and `oidc_subject` (unique together, one IdP account
   maps to at most one user). Only an **active** account is linked.
3. Nothing else is accepted:

| Case | Response | Audit |
| --- | --- | --- |
| Token refused (signature, algorithm, `iss`, `aud`/`azp`, time, nonce, email, MFA) or replayed | 401 `invalid_credentials` | none (no account is known); logged |
| No account with that email, or several differing only by case | 401 `invalid_credentials`; **no user is created** | none; logged |
| Account already linked to another IdP account (`sub`) | 401 `invalid_credentials`; the link is not overwritten | `auth.sign_in_refused`, `error_code=oidc_identity_mismatch` |
| Account locked by failed password attempts | 401 `invalid_credentials`, as password login | `auth.sign_in_refused`, `error_code=account_locked` |
| Account deactivated | 403 `inactive_user`, as password login | `auth.sign_in_refused`, `error_code=inactive_user` |
| Success | 200, the same session token as password login (same claims, `ver`) | `auth.signed_in`, `fields_updated=[oidc_issuer, oidc_subject]` on the first sign-in |

Every SSO audit event carries `auth_method=oidc` (the only new audit metadata
key). Password sign-ins are not audited on success today, only lockouts; the
`auth_method` key is ready if they are added.

### Unlinking an account

When a user's IdP account is replaced (a new `sub`), the old link refuses the
new account. An operator clears it with the owner login:

```sql
UPDATE users SET oidc_issuer = NULL, oidc_subject = NULL WHERE email = 'name@hospital.example';
```

The next SSO sign-in links the account again by email. Consider "sign out
everywhere" (`POST /api/v1/auth/logout-all` as that user, or bumping
`token_version`) at the same time.

## Disabling single sign-on

* **API:** `OIDC_ENABLED=false` and restart. The exchange endpoint answers 404
  and no ID token is accepted. Sessions already issued stay valid until they
  expire or are revoked (`logout-all`).
* **BFF:** remove `OIDC_ISSUER` (or any required `OIDC_*` value) and restart.
  The login page no longer offers SSO; the start and callback routes send the
  browser back to the login page with the generic message.
* Password sign-in is unaffected either way. Existing links stay in `users`
  and are used again if SSO is switched back on; clear them as above to start
  over.

## Verification

| What | Where |
| --- | --- |
| ID token verification (signature, algorithms incl. `none`/HS256/key confusion, `iss`, `aud`, `azp`, time, nonce, email, MFA, JWKS errors) | `backend/tests/test_oidc_verifier.py` (offline) |
| Rate limit shared with password login | `backend/tests/test_oidc_sign_in_rate_limit.py` (offline) |
| Exchange endpoint: session, MFA, refusals, unknown email creates no user, inactive and locked users, linking and email change, replay, 404 when disabled, audit rows | `backend/tests/test_auth_oidc.py` (PostgreSQL) |
| BFF routes: state mismatch, forged/expired cookie, S256 challenge, nonce passthrough, cookie flags, same session cookie as password login, open-redirect guard | `frontend/tests/oidc-routes.test.ts` |
| Login page offers SSO only when configured | `frontend/tests/oidc-login-page.test.tsx` |
