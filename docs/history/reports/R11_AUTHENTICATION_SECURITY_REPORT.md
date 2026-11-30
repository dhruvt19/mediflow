# R11 — dummy-hash authentication

## Status

PASS. Verified by tests. No timing assertion was added.

## Behavior

`AuthService.authenticate` always calls `verify_password`.

- Existing user: the stored hash is verified. A match for an active user returns that user. A match for an inactive user raises `InactiveUserError`. A mismatch raises `InvalidCredentialsError` ("Incorrect email or password.").
- Unknown email: `dummy_password_hash()` supplies a process-cached bcrypt hash of the non-credential string `not-a-user-account`. `verify_password` runs on that hash. The attempt is still rejected with `InvalidCredentialsError`, including the case where verification of the dummy hash returns true.
- `TypeError` or `ValueError` from the verifier becomes the same generic rejection.

`dummy_password_hash()` is in `backend/app/security/password.py`. It uses the application's `hash_password` (bcrypt) and caches the result on the process.

## Tests

Command, from `backend`, with `--noconftest` so no database is required:

```text
.\.venv\Scripts\python.exe -m pytest --noconftest -p no:cacheprovider -q tests\test_auth_dummy_hash.py tests\test_password_policy.py --tb=short
```

Result: **75 passed**, exit 0, 25.69s.

`tests/test_auth_dummy_hash.py` covers:

- unknown email calls `verify_password` with the dummy hash and is rejected
- unknown email is rejected even when the verifier returns true
- an existing user verifies the stored hash
- a wrong password stays a generic rejection
- an inactive user with a matching password raises `InactiveUserError`
- a verifier `ValueError` becomes a generic rejection
- the dummy hash is a real bcrypt hash (`$2…`) and is cached

Database-backed `tests/test_auth.py` passed in the final R13 run on `127.0.0.1:5563/mediflow_stage3` (127 passed, 0 failed).

## Not claimed

A dummy-hash check does not make the whole login request constant-time. No response-time assertion was added.
