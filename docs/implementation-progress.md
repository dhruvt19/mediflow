# MediFlow implementation progress

This file records completed remediation work against
`docs/project-audit-2026-10-21.md`. Each entry states the verified cause, the
change, the evidence, and what remains. Add new entries below; do not rewrite
earlier entries.

---

## MF-43 — bcrypt 72-byte password boundary (P1)

**Date:** 21 October 2026. **Status:** Fixed. Isolated verification passed.
DB-backed verification is blocked (see Verification).

### Verified cause

The audit finding was reproduced against the current working tree before any
change:

- `UserCreate.password` allowed 8–128 **characters** (`max_length=128`).
- `hash_password` and `verify_password` passed `password.encode("utf-8")`
  directly to bcrypt 4.3.0 (installed; `pyproject.toml` pins `bcrypt>=4.1,<5.0`).
- bcrypt 4.3.0 reads only the first 72 bytes and silently ignores the rest.
  Reproduction: hash `72-byte prefix + "suffix-one"`; then `72-byte prefix +
  "suffix-two"` and the bare 72-byte prefix both verified as `True`.
- 40 × `é` (40 characters, 80 bytes) passed the schema. Multibyte input reaches
  the boundary with fewer than 72 characters.

Probed and **not** defective in bcrypt 4.3.0: NUL bytes are hashed exactly (no
NUL truncation); `$2a$`, `$2b$`, `$2y$` hashes verify; malformed hashes raise
`ValueError`; a non-bytes hash raises `TypeError`.

### Chosen solution

Keep bcrypt and the existing hash format. Enforce one explicit byte limit in
one place. Reject input above the limit; never truncate it.

Policy, applied identically at registration, login, and administrator
provisioning:

| Rule | Unit | Value | Enforced in |
| --- | --- | --- | --- |
| Minimum length | Unicode code points | 8 | `UserCreate` (`min_length`) |
| Maximum length | UTF-8 bytes | 72 | `encode_password` (shared) |
| Text must be UTF-8 encodable | — | — | `encode_password` (shared) |
| New hash format | — | bcrypt `$2b$`, cost 12 | `hash_password` (unchanged) |

Behavior above the limit:

- **Registration (`POST /api/v1/auth/register`):** HTTP 422. Error type
  `password_policy`. The existing redaction layer replaces the message with the
  generic policy text and omits the input. No repository call.
- **Login (`POST /api/v1/auth/login`):** HTTP 401 `invalid_credentials`, the
  existing contract. bcrypt is not called with the over-limit candidate.
  The rejection depends only on input length, so it reveals nothing about
  whether an account exists.
- **Administrator provisioning (`python -m app.provision_admin`):** exits with
  code 2 and an `argparse` error listing field and message only (no input, no
  context). No database session is opened. Previously any invalid password
  produced a raw `ValidationError` traceback.
- **`hash_password` called directly:** raises `PasswordPolicyError`
  (a `ValueError`). Schemas reject first; this is defence in depth.
- **`verify_password` called directly:** returns `False`.

Why this option instead of a new algorithm (for example Argon2id):

- The audit allowed either a byte-aware limit or a non-truncating scheme.
- The limit fixes the defect with no new dependency, no hash-format dispatch,
  and no migration code. 72 bytes still admits long passphrases and all
  common password-manager outputs.
- A new algorithm would not remove the legacy ambiguity: an existing bcrypt
  hash still cannot confirm bytes after the 72nd. That decision is the same
  under either option.
- Pre-hashing (for example SHA-256 then bcrypt) was rejected. It is a custom
  composition with known pitfalls (hash shucking, NUL bytes in raw digests).

Privacy controls in the change:

- `PasswordPolicyError` messages never include the password.
- `UnicodeEncodeError` stores the full input in `.object`. `encode_password`
  raises its own error outside the `except` block, so no traceback chains it
  (tested: `__context__` and `__cause__` are `None`).
- No new logging was added.

### Existing-hash compatibility

1. **Hashes of passwords up to 72 bytes (expected to be all synthetic accounts):**
   unchanged behavior. bcrypt verified the full input when they were created
   and still does. Tested for `$2b$`, `$2a$`, `$2y$` variants with ASCII and
   multibyte passwords at the limit.
2. **Hashes created from passwords over 72 bytes (possible before this fix):**
   bcrypt stored only the first 72 bytes. The account owner's full password is
   now rejected at login (`401`). The exact 72-byte prefix still verifies,
   because that prefix is the entire secret bcrypt recorded. No other value
   verifies. This is tested and documented as a compatibility contract, not a
   bypass: an attacker must know the full 72 recorded bytes.
   **Qualification:** this holds only when byte 72 ends on a UTF-8 character
   boundary. If byte 72 falls inside a multibyte character, the recorded
   prefix ends with an incomplete UTF-8 sequence. No text password encodes to
   those bytes, so that account cannot log in with any password. It needs an
   operator reset. See the addendum below.
3. **No automatic rehash.** The code never rehashes on login. An ambiguous
   legacy login is never upgraded as though the full password was verified.
4. **Affected accounts cannot be identified offline.** A bcrypt hash does not
   record input length. Affected users identify themselves by a failed login.

### Migration or reset implications

- **No schema migration.** No Alembic revision. Column and hash format unchanged.
- **No global password reset.** Accounts with passwords of 72 bytes or fewer
  are not affected.
- **Targeted reset is required** for any account whose original password
  exceeded 72 bytes. The project has no password-reset or account-administration
  flow (audit MF-29). Until one exists, an operator must reset such an account
  out of band. Seeded and fixture passwords in this repository are short ASCII
  (`StrongPassw0rd!`, `Synthetic-only-connected-password-12`,
  `Synthetic-only-p0-password`), so known synthetic accounts are not affected.
  The protected Phase-12 database was not inspected (unavailable, and must not
  be modified).

### Dependency compatibility

- No dependency was added, removed, or re-pinned.
- Stored `$2b$` hashes are a stable format across bcrypt releases.
- Newer bcrypt major versions may reject over-72-byte input themselves rather
  than truncate. That was not tested here. The explicit check makes MediFlow's
  behavior independent of that library behavior, because over-limit input
  never reaches bcrypt.

### Changed files

- `backend/app/security/password.py` — `PASSWORD_MIN_CHARACTERS`,
  `PASSWORD_MAX_BYTES`, `PasswordPolicyError`, `encode_password`; hash and
  verify use it.
- `backend/app/schemas/user.py` — the password field uses the shared constants
  and a validator (error type `password_policy`); the 128-character cap is
  removed. Pre-existing uncommitted edits (`hide_input_in_errors`,
  `repr=False`) are preserved.
- `backend/app/provision_admin.py` — invalid payload exits cleanly before any
  database session.
- `backend/tests/test_password_policy.py` — new; 67 tests, no database.
- `docs/implementation-progress.md` — this file.

No frontend change: the only frontend password field is the login form. It has
no length rule, and the backend is the authority.

### Commands and results

Run from `backend`. Isolated runs use `--noconftest` to avoid the legacy
create/drop schema fixture (audit MF-23).

| Command | Result |
| --- | --- |
| `pytest tests/test_password_policy.py --noconftest -p no:cacheprovider -q` | **Passed:** 67 passed |
| Same, with a temporary out-of-repo plugin that restores the old truncating `encode_password` | **Failed as intended:** 36 failed, 31 passed (tests detect the defect) |
| `pytest tests/test_password_policy.py tests/test_validation_redaction.py tests/test_jwt_validation.py tests/test_jwt_configuration.py phase12_e2e/test_p0_unit.py tests/security_adversarial/test_documentation_trust_boundary.py --noconftest -p no:cacheprovider -q --deselect <DB-only test_L_authorization_rejects_other_encounter_before_grounding>` with `PHASE12_EVIDENCE_DIR` set to an existing temp directory | **Passed:** 370 passed, 1 deselected |
| `ruff check .` | **Passed** |
| `ruff format --check .` | **Passed:** 416 files formatted |
| `pylint app/security/password.py app/schemas/user.py app/provision_admin.py` | **Passed:** 10.00/10 |
| `pylint app` | Pre-existing result only: 9.95/10; the single error is the known platform-guarded `E1101 os.O_DIRECTORY` (audit MF-38). No new message from changed files. |
| `tests/test_auth.py`, guarded `phase12_e2e.run` connected/security suites | **Blocked:** protected PostgreSQL `127.0.0.1:5543` is closed. Not run. |

A first run of the related suites showed 1 failure and 1 error. The failure was
a test-setup error: the evidence directory did not exist. The error is the
known DB-only case. Neither involved password code. Both were resolved by
creating the directory and deselecting the DB-only case, as in the audit.

Warnings observed (pre-existing, unchanged): Starlette `BlockingPortal`
deprecation; Pydantic `UnsupportedFieldAttributeWarning` for `repr=False`
raised during route schema generation.

### Remaining risks

- **DB-backed auth tests not rerun.** `tests/test_auth.py` and the guarded
  Phase-12 suites need the protected database. Run them through
  `python -B -m phase12_e2e.run` after service restoration (audit MF-02).
- **Legacy long-password accounts need an operator reset**, and no reset flow
  exists (MF-29).
- **Login timing still distinguishes unknown emails.** `authenticate` skips
  bcrypt when the email is unknown. This is pre-existing, outside MF-43, and
  unchanged.
- **No Unicode normalization.** Passwords are compared byte-exactly. A
  visually identical password entered in a different normalization form (NFC
  versus NFD) does not match. This is unchanged from before; adding
  normalization would break existing hashes and needs its own decision.
- **No login rate limiting** (MF-05) and no breached-password check. Unchanged.

### Next recommended task

**MF-04** (P1): keep one idempotency key per logical submission across
ambiguous retries in `frontend/lib/use-json-mutation.ts` and
`frontend/lib/use-upload-mutation.ts`, with a lost-response-after-commit
regression.

### Addendum (21 October 2026): legacy boundary inside a multibyte character

**Case.** Legacy password `"a" * 70 + "€" + "-original-tail"`. The euro sign is
E2 82 AC at bytes 71–73. bcrypt recorded bytes 1–72: seventy `a` bytes, then
E2 82. That byte sequence is not valid UTF-8.

**Verified behavior.**

- The raw recorded bytes verify through bcrypt directly. This confirms what
  bcrypt stored.
- Decoding the recorded bytes as UTF-8 raises `UnicodeDecodeError`. No text
  password encodes to them.
- Through `verify_password`, every candidate is rejected: the full legacy
  password, `"a" * 70 + "€"` (73 bytes, over the limit), `"a" * 70`,
  `"a" * 71`, `"a" * 72`, and the replacement-character and ignore-errors
  decodings of the recorded bytes.

**Consequence.** Legacy long-password accounts fall into two groups:

- If byte 72 ends on a character boundary, the 72-byte prefix still verifies.
- If byte 72 splits a character, no password verifies, and the account needs
  an operator reset.

Neither case grants access to a password other than the recorded secret.
Neither case rehashes. The two groups cannot be distinguished offline,
because a bcrypt hash does not record the input.

**Change.** One new test in `backend/tests/test_password_policy.py`:
`test_legacy_hash_whose_boundary_splits_a_character_matches_no_text_password`.
The docstring of the neighboring prefix-compatibility test now states the
character-boundary condition. No application code changed.

**Commands and results** (run from `backend`):

| Command | Result |
| --- | --- |
| `pytest tests/test_password_policy.py --noconftest -p no:cacheprovider -q` | **Passed:** 68 passed |
| `ruff check tests/test_password_policy.py` | **Passed** |
| `ruff format --check tests/test_password_policy.py` | **Passed** |
| `tests/test_auth.py`, guarded `phase12_e2e.run` connected/security suites | **Pending (blocked):** protected PostgreSQL `127.0.0.1:5543` unavailable. Not run. |

Database-backed verification of MF-43 remains pending. It must run through the
guarded runner after the protected service is restored.

---

## MF-04 — stable idempotency keys across retries (P1)

**Current status (21 October 2026):** Frontend implementation complete;
backend transaction/recovery verification pending. See "MF-04 backend
transaction boundary investigation" at the end of this entry.

**Date:** 21 October 2026. **Status (first pass):** Fixed in the two shared
mutation hooks. Mocked verification passed. Real end-to-end verification
(Next.js proxy, FastAPI, PostgreSQL) is pending: the protected database is
unavailable.

### Verified cause

- `useJsonMutation.mutate` and `useUploadMutation.upload` called
  `newIdempotencyKey()` on every invocation. Retries are manual (the user
  submits again after an error), so every retry carried a new key.
- After a lost response, the backend therefore saw a new request, ran the
  operation again, and could create a duplicate (for example a second payment
  within the remaining balance, or a second stored file).
- The only concurrency guard was the React `loading` state. Two calls in the
  same tick (before a re-render) both sent requests with different keys.

### Backend contract (inspected, unchanged)

`IdempotencyService.run` (`backend/app/services/idempotency_service.py`),
called through `run_idempotent`:

- A key is unique per `(Idempotency-Key, endpoint)`. The endpoint string
  includes the method and resource path.
- Authorization runs before reservation and before replay.
- A fresh key reserves a row, runs the operation, and stores the **success**
  response in the same transaction.
- If the operation raises, the transaction rolls back. Nothing is stored and
  the key stays free.
- Same key + same fingerprint + stored response: replay it. The operation does
  not run again.
- Same key + different fingerprint: 409 `idempotency_key_reused`.
- Same key while the first request has not committed: 409
  `idempotency_key_replay_in_progress`.
- The upload fingerprint includes the SHA-256 of the file bytes.

Consequence: resending the same key with the same payload is always safe.
Sending a new key after an ambiguous failure is what duplicates effects.

### Design

New module `frontend/lib/idempotent-submission.ts`:

- `IdempotentSubmitter` (one per hook instance, created once with
  `useState`) owns the pending key and the in-flight request.
- `jsonSubmissionFingerprint(method, path, body)` is method + path +
  canonical JSON (object keys sorted, so equivalent bodies match).
- `uploadSubmissionFingerprint(path, form)` is the path + ordered form fields.
  A file is identified by name, size, type and `lastModified`. Its bytes are
  not read, and the backend content hash remains the authority.
- `dispositionForStatus(status, errorCode)` is the retry policy.

The hooks keep their public API (`mutate`/`upload`, `loading`, `error`,
`setError`). No caller changed.

Key rules:

| Situation | Key used |
| --- | --- |
| Same fingerprint as the pending submission | Same key (retry) |
| Different fingerprint (payload, method or path changed) | New key; replaces the pending one |
| After success, or after a "clear" failure | New key on the next submission |
| New hook instance (remount, navigation, reload) | New key |

Retry policy: when the pending key is retained or cleared.

| Outcome | Pending key | Reason |
| --- | --- | --- |
| Transport failure, abort, timeout (`fetch` rejects) | Retained | The server may have committed |
| 2xx with an unreadable body | Retained | Committed; the retry replays the stored body |
| 5xx (500, 502, 503, 504) | Retained | Uncertain or transient; same-key retry is safe |
| 408, 429 | Retained | Transient |
| 409 `idempotency_key_replay_in_progress` | Retained | The first attempt may still commit |
| 400, 413, 422 (validation) | Cleared | Not committed; input must change |
| 401, 403 | Cleared | Not committed under this session/role |
| 404, 409 domain conflicts | Cleared | Not committed; state must change |
| 409 `idempotency_key_reused` | Cleared | The key belongs to different content |
| 2xx with a body | Cleared | Done; the next submission is new |

The code never retries automatically. One `mutate`/`upload` call sends at most
one request.

In-flight rule: while a request is in flight, an identical submission
shares the same promise and result. A different submission returns `null` and
sends nothing. It does not change `loading` or `error`.

User messages for ambiguous outcomes now say the request may have been saved
and tell the user to submit again **without changes**. If the user edits the
form instead, the change is a new submission with a new key by design. The
backend cannot then detect the earlier commit; resource rules
(state machines, balances, `expected_version`) are the only protection.

Scope, privacy and reload:

- **Operation scope:** method + path are part of the fingerprint, and the
  backend scopes keys per endpoint.
- **Session scope:** state lives in memory in one mounted component. Login and
  logout navigate away and unmount it. A 401/403 clears the key. The browser
  cannot read the httpOnly session token, so no session id is mixed in.
- **Storage:** nothing is written to localStorage, sessionStorage, cookies or
  logs (tested). The pending fingerprint, which contains form values, is held
  in memory only, like the form state itself.
- **Page reload: recovery does not survive.** After a reload the hook starts
  with no pending key, so a resubmission is a new submission. Persisting the
  key would require storing the payload fingerprint (clinical and payment
  data) in browser storage. That was rejected.

### Changed files

- `frontend/lib/idempotent-submission.ts` — new; submitter, fingerprints, policy.
- `frontend/lib/use-json-mutation.ts` — uses `IdempotentSubmitter`.
- `frontend/lib/use-upload-mutation.ts` — uses `IdempotentSubmitter`.
- `frontend/tests/idempotent-submission.test.tsx` — new; 33 tests.
- `docs/implementation-progress.md` — this entry.

Both hook files already had uncommitted changes. They were rewritten in place
with the same exported API. `frontend/lib/idempotency-key.ts` (pre-existing,
untracked) is unchanged.

### Tests (mocked)

The tests use `renderHook` with a simulated backend that copies
`IdempotencyService` rules (reserve, commit once, store success, replay,
`idempotency_key_reused`, `idempotency_key_replay_in_progress`, upload byte
fingerprint). They prove:

1. Commit followed by a lost response: the retry uses the same key, the result
   is replayed, and the effect count is 1. A reordered equivalent body also
   reuses the key.
2. Changed payload, method or path: a different key, including after an
   ambiguous failure. No key is ever sent with two payloads.
3. A new submission after success: a different key, effect count 2.
4. Concurrent identical calls: one request, one effect, both callers get the
   result. A concurrent different call is refused with no request.
5. Upload retry: the same key, equivalent fields and file bytes, effect count 1.
   A different file or field gets a different key. Same metadata but different
   bytes: the server returns `idempotency_key_reused`, the key is cleared, and
   the next attempt is new.
6. Policy table: 11 retained outcomes and 8 cleared outcomes, each with one
   request per call (no automatic retry). The upload hook follows the same
   policy. A disconnected attempt that is still running returns
   `idempotency_key_replay_in_progress`, keeps the key, and later replays the
   single commit.
7. A remount gives a new key (documents the reload limitation). No browser
   storage is written.

Two mutation checks confirmed that the tests detect regressions. Both
temporary edits were reverted.

### Commands and results

Run from `frontend`:

| Command | Result |
| --- | --- |
| `npm.cmd test -- --pool=threads --maxWorkers=2 tests/idempotent-submission.test.tsx` | **Passed:** 33 passed |
| Same, with a temporary edit forcing a new key on every attempt (old behavior) | **Failed as intended:** 17 failed, 16 passed |
| Same, with a temporary edit removing the in-flight guard | **Failed as intended:** 1 failed (concurrency test), 32 passed |
| `npm.cmd test -- --pool=threads --maxWorkers=2` | **Passed:** 7 files, 93 tests (60 existing + 33 new) |
| `npm.cmd run type-check` | **Passed** |
| `npm.cmd run lint` | **Passed** |
| `npm.cmd run build` | **Passed.** The build rewrote `next-env.d.ts`; the pre-build copy was restored and git shows no change. |
| Browser → Next.js proxy → FastAPI → PostgreSQL retry | **Pending (blocked):** protected PostgreSQL `127.0.0.1:5543` unavailable; no backend running. |

Warnings observed (pre-existing): the Vite "ESM syntax in a file loaded as
CommonJS" config warning (audit MF-40).

### Limitations and remaining risks

- **Mocked only.** The simulated backend copies the documented service rules.
  The real proxy and database path still need a guarded connected run.
- **No recovery across reload or remount** (by design; see above).
- **One pending submission per hook instance.** If an ambiguous attempt is
  followed by a different submission from the same hook, the first key is
  dropped. Retrying the first operation later gets a new key.
- **Same-pattern sites outside the two hooks are unchanged:**
  `ClinicalProposals` decision POST, `WorkflowStartButton`,
  `WorkflowReviewActions`. They create a new key per attempt. They also have
  backend guards (`expected_version`, `workflow_already_exists`, workflow
  state checks) that limit duplicates. Migrating them to `IdempotentSubmitter`
  is a separate change.
- **Endpoints that ignore `Idempotency-Key`** get no protection from the
  key. Resending the key is harmless there.
- **No client request timeout.** A hung request keeps the form busy. Server
  transport timeouts and error mapping are audit MF-25.
- **Retained 5xx keys** replay nothing after a rolled-back failure, so a
  same-key retry runs the operation again. This is the intended safe retry.

### Next recommended task

**MF-03** (P1): review and publish a compatible offline evaluation baseline
for dataset 1.4.0 / lexicon 1.2.0 with provenance, so
`python -m app.evaluation.cli evaluate regression` runs. It needs no protected
database or paid provider calls.

### MF-04 follow-up (21 October 2026): unresolved recovery and upload content identity

**Status:** Both gaps found in review are fixed in the two shared hooks.
Mocked verification passed. Real-stack verification is still pending. The
first MF-04 implementation above is kept for history. This follow-up
**supersedes** its upload-identity design, its "one pending submission per
hook instance" limitation, and its metadata-collision test.

#### Gap 1: an uncertain submission was discarded by the next submission

**Cause (first implementation).** One pending slot. Sequence: A commits and
its response is lost; the user submits B; B replaced A's key; retrying A
received a fresh key and could create a second effect.

**Fix.** `IdempotentSubmitter` keeps a map `fingerprint → key` for every
submission that is in flight or unresolved:

- An entry is added when a new submission starts.
- An entry is removed only on a final outcome: success, or a "clear" 4xx
  (policy table unchanged).
- An uncertain outcome keeps the entry, so retrying A after B reuses A's key.
- **Bound:** `DEFAULT_UNRESOLVED_LIMIT = 8` entries per hook instance. At the
  limit, a **new** submission is refused with no request, and the user sees
  `UNRESOLVED_LIMIT_MESSAGE` ("Earlier submissions on this form could not be
  confirmed. Submit one of them again without changes ..."). A retry of an
  existing entry is still allowed. **Entries are never evicted.**
- Memory: each entry holds one fingerprint string. For JSON it contains the
  canonical body; for uploads it contains field values and file digests, not
  file bytes. It is held in memory only and discarded on unmount or reload
  (unchanged).

#### Gap 2: upload identity used metadata, not content

**Cause (first implementation).** File identity was name + size + MIME type +
`lastModified`. Different bytes with identical metadata shared a key (the
server then refused it with `idempotency_key_reused`) and could share an
in-flight result.

**Fix.** `uploadSubmissionIdentity(path, form)` (async) builds the identity
from the ordered form fields. Each file contributes **SHA-256 of its bytes**
(Web Crypto `crypto.subtle.digest`), size, and MIME type. These are the file
attributes the backend fingerprints (`sha256`, `size_bytes`, `content_type`;
the name travels in the `original_filename` field). So the client neither
splits nor merges what the server treats as one payload. File name and
`lastModified` alone no longer affect identity.

Concurrency with asynchronous hashing:

- `submit()` takes the in-flight slot **synchronously**, before hashing
  starts. The slot holds the identity promise.
- A concurrent call waits for both identities and shares the in-flight result
  only if both are verifiable and equal. Otherwise it returns `busy`, sends no
  request, and does not change `loading` or `error`.
- If a file cannot be read, the identity rejects. The result is
  `UNREADABLE_PAYLOAD_MESSAGE`, with no request and no key.
- JSON identities are synchronous. `fetch` is still dispatched in the same tick
  as the click, as before MF-04.

**Insecure context (no `crypto.subtle`, for example plain HTTP on a non-localhost
host).** Content equivalence cannot be proven, so the upload gets a unique
identity: a fresh key per attempt, never retained, never shared with a
concurrent call. After an ambiguous failure the user sees
`UNVERIFIABLE_AMBIGUOUS_MESSAGE` and is told to check whether it was saved.
This mode does **not** recover lost upload responses. That is the pre-MF-04
behavior, now stated explicitly instead of claiming a safe retry.

#### Hook behavior change

Both hooks decide synchronously whether a call **owns** the submission or
**joins** one in flight (`submitter.busy`). Only the owner changes `loading` and
`error`. The public hook API is unchanged, and no caller changed.

#### Changed files (follow-up)

- `frontend/lib/idempotent-submission.ts` — unresolved map with a bound and no
  eviction; async content identity for uploads; slot taken before hashing;
  `admits()` removed and `busy`/`unresolvedCount` added; synchronous dispatch
  for JSON.
- `frontend/lib/use-json-mutation.ts` — owner/joiner handling.
- `frontend/lib/use-upload-mutation.ts` — content identity and owner/joiner
  handling.
- `frontend/tests/idempotent-submission.test.tsx` — 42 tests (was 33).
- `docs/implementation-progress.md` — this section.

#### Regressions added or replaced (mocked)

- **A lost → B → retry A:** keys are A, B, A; A's retry replays `effect-1`;
  total effects 2. A second test keeps three uncertain submissions and
  retries them in reverse order with their original keys.
- **Different bytes, identical metadata, sequential:** **replaces** the old
  test that accepted the collision. The second file gets a new key and is
  stored with no `idempotency_key_reused`. The uncertain original remains
  retryable under its own key.
- **Different bytes, identical metadata, concurrent:** one request (the first
  file's bytes); the second call returns `null`, does not share the result,
  and creates no effect.
- **Identical bytes, different `lastModified`, concurrent:** one request; both
  calls get the same result.
- **Unchanged upload after an uncertain result:** a disconnected attempt,
  then `replay_in_progress`, then a replay. One key, one effect. (The earlier
  lost-response upload test is kept.)
- **Limit:** with limit 2, the third new submission is refused with no
  request. Both uncertain keys survive and are reused. Resolving one frees a
  slot. A 5xx keeps the entry; a 422 frees it.
- **Unreadable file:** no request; the readable-failure message is shown.
- **No Web Crypto:** unique key per attempt, the explicit message, and
  concurrent identical uploads are not merged.

Mutation checks (each edit temporary and reverted; `MF04_MUTATION` markers
confirmed absent afterwards):

| Temporary defect | Result |
| --- | --- |
| Evict all unresolved entries when a new submission starts | 4 failed (A→B→A, multiple uncertain, sequential upload recovery, limit) |
| File identity from name/`lastModified`/size/type instead of bytes | 4 failed (sequential and concurrent different bytes, identical bytes, unreadable file) |
| Check the in-flight slot before hashing but take it after (TOCTOU) | 4 failed (all concurrency tests: JSON, upload different bytes, upload identical bytes, no-Web-Crypto) |

A first concurrency mutation (doing both the check and the take after
hashing) failed only the unreadable-file test. In single-threaded JavaScript,
a check followed immediately by a take, with no `await` between them, cannot
race. That mutation was therefore not a real defect. The TOCTOU version above
is the meaningful check.

#### Commands and results (follow-up)

Run from `frontend`:

| Command | Result |
| --- | --- |
| `npm.cmd test -- --pool=threads --maxWorkers=2 tests/idempotent-submission.test.tsx` | **Passed:** 42 passed |
| `npm.cmd test -- --pool=threads --maxWorkers=2` (first run) | **Failed:** 14 failed, 88 passed. Existing form tests read `fetch` calls synchronously after a click; the new code awaited the identity before dispatch, even for JSON. Fixed by awaiting only promise identities. |
| `npm.cmd test -- --pool=threads --maxWorkers=2` (after fix) | **Passed:** 7 files, 102 tests (60 existing + 42 new) |
| `npm.cmd run type-check` | **Passed** |
| `npm.cmd run lint` | **Passed** |
| `npm.cmd run build` (after fix) | **Passed.** `next-env.d.ts` was rewritten by the build and restored; git shows no change. |
| Browser → Next.js proxy → FastAPI → PostgreSQL retry and upload replay | **Pending (blocked):** protected PostgreSQL `127.0.0.1:5543` unavailable; no backend running. |

All results above are **mocked**: `fetch` is a simulated backend that copies
the documented `IdempotencyService` rules. No proxy, FastAPI process,
database, or real file store was involved.

#### Still unresolved (not fixed by MF-04)

Only `useJsonMutation` and `useUploadMutation` are fixed. These direct-fetch
sites still create a new key per attempt and are **open**:

- `frontend/components/proposals/ClinicalProposals.tsx` — decision POST.
- `frontend/components/workflow/WorkflowStartButton.tsx`.
- `frontend/components/workflow/WorkflowReviewActions.tsx`.

Do not describe all frontend mutations as idempotent until these are migrated
and tested.

Other remaining limits:

- No recovery across reload or remount (by design).
- Hashing reads each file fully into memory once per attempt (bounded by the
  backend upload size limit).
- In an insecure context, uploads have no lost-response recovery.
- At the unresolved limit, the user must retry an earlier uncertain submission
  or reload. The UI does not list which submissions are unresolved.
- No client request timeout (MF-25).

#### Next recommended task

Migrate the three direct-fetch sites above to `IdempotentSubmitter`, with the
same regressions. Then run the guarded connected suite once the protected
database is restored. MF-03 stays next in audit priority order and needs no
database.

### MF-04 follow-up 2 (21 October 2026): fail closed without content hashing

**Status:** Fixed. Mocked verification passed. Real-stack verification is
still pending. This section **supersedes** the "Insecure context" paragraph
of follow-up 1 and its "In an insecure context, uploads have no lost-response
recovery" limitation.

**Cause.** In follow-up 1, when `crypto.subtle` was unavailable, each upload
attempt got a unique identity and a fresh key. A retry after a lost response
could store a second copy of an upload that had already committed.

**Fix (fail closed).**

- `uploadSubmissionIdentity` throws `UploadHashingUnavailableError` when
  `globalThis.crypto.subtle.digest` is not a function.
- `IdempotentSubmitter.run` maps that rejection to
  `UPLOAD_HASHING_UNAVAILABLE_MESSAGE`. The attempt ends **before key
  allocation and before `send`**, so no request is sent and no key is created.
  The message says that uploads need a browser and connection that support
  secure content hashing (Web Crypto over HTTPS or localhost), and that nothing
  was uploaded.
- A concurrent call under the same condition is refused (`busy`) and sends
  nothing.
- The `recoverable` flag and `UNVERIFIABLE_AMBIGUOUS_MESSAGE` were removed.
  Every accepted submission now has a provable identity.
- No custom cryptography was added. SHA-256 comes only from Web Crypto.
- JSON mutations are unaffected; their identity needs no hashing.

**Operational consequence.** Uploads do not work on a plain-HTTP origin
other than localhost. A deployment must serve the frontend over HTTPS for
uploads. This is a deliberate availability-for-safety trade-off.

**Changed files.**

- `frontend/lib/idempotent-submission.ts` — fail-closed identity, new error
  class and message, `recoverable` removed.
- `frontend/lib/use-json-mutation.ts` — identity literal no longer passes
  `recoverable`.
- `frontend/tests/idempotent-submission.test.tsx` — **replaced** the test
  that accepted fresh-key retries without Web Crypto. The new parametrized
  regression covers two cases: no `crypto.subtle`, and `subtle` without
  `digest`. In each case three sequential attempts and two concurrent attempts
  send **zero requests**, allocate **zero keys** (`randomUUID` and
  `getRandomValues` are never called), cause zero effects, show the new
  message, and leave `loading` false.
- `docs/implementation-progress.md` — this section.

The recovery map (bounded, no eviction) and the SHA-256 content identity from
follow-up 1 are unchanged.

**Commands and results** (run from `frontend`; all **mocked**):

| Command | Result |
| --- | --- |
| `npm.cmd test -- --pool=threads --maxWorkers=2 tests/idempotent-submission.test.tsx` | **Passed:** 43 passed |
| Same, with a temporary edit restoring the fresh-key fallback | **Failed as intended:** 2 failed (both fail-closed cases), 41 passed. Edit reverted; no `MF04_MUTATION` marker remains. |
| `npm.cmd test -- --pool=threads --maxWorkers=2` | **Passed:** 7 files, 103 tests (60 existing + 43 MF-04) |
| `npm.cmd run type-check` | **Passed** (exit 0) |
| `npm.cmd run lint` | **Passed** (exit 0) |
| `npm.cmd run build` | Not rerun for this follow-up (not requested). Last passing build was follow-up 1. |
| Browser → Next.js proxy → FastAPI → PostgreSQL retry and upload replay | **Pending (blocked):** protected PostgreSQL `127.0.0.1:5543` unavailable. |

**Still pending (unchanged):**

- Real-stack verification of MF-04 (proxy, FastAPI, PostgreSQL, file store).
- Direct-fetch sites that still create a new key per attempt (**open**):
  `ClinicalProposals.tsx` decision POST, `WorkflowStartButton.tsx`,
  `WorkflowReviewActions.tsx`.
- Other limits from follow-up 1 remain: no recovery across reload, full-file
  hashing in memory, the unresolved limit with no list of entries in the UI,
  and no client request timeout (MF-25).

### MF-04 follow-up 3 (21 October 2026): direct-fetch mutation paths

**Status:** Fixed. Mocked verification passed. Real-stack verification is
still pending. This section closes the "direct-fetch sites (**open**)" item
of follow-up 2. No frontend mutation path now creates a key per attempt:
`newIdempotencyKey` is called only inside `IdempotentSubmitter`.

**Cause (verified).** Three components called `fetch` directly with
`newIdempotencyKey()` on every attempt:

- `ClinicalProposals.tsx` decision POST;
- `WorkflowStartButton.tsx`;
- `WorkflowReviewActions.tsx` (approve, reject, reject-and-regenerate).

A retry after a lost response therefore never matched the committed request.
The effect of that differed by endpoint:

- **Decision.** The backend version check returned 409, so the clinician saw
  "This proposal changed before your decision was saved" for a decision that
  had in fact been saved.
- **Start.** One-workflow-per-encounter returned 409 "already exists" for a
  start that had succeeded.
- **Approve and reject.** The workflow was no longer paused, so the retry got
  409 instead of the result.
- **Reject-and-regenerate.** No domain check stops a duplicate. The review
  interrupt stays open, so a fresh-key retry **regenerated a second time**
  and used up another regeneration attempt.

**Backend contract (inspected, unchanged).**

- `POST /api/v1/workflows`, `POST /api/v1/workflows/{id}/resume` and
  `POST /api/v1/clinical-proposals/{id}/decision` all use `run_idempotent`,
  with `authorize` running before reservation and replay.
- The proxy routes `app/api/workflows/route.ts`,
  `app/api/workflows/[workflowId]/resume/route.ts` and
  `app/api/clinical-proposals/[proposalId]/decision/route.ts` relay
  `Idempotency-Key` through `proxyMutation`.

**Design.**

- Each component holds one `IdempotentSubmitter` for its lifetime
  (`useState(() => new IdempotentSubmitter())`). Recovery, concurrency
  sharing, retain/clear and the unresolved limit are the same as for the
  shared hooks. There are no automatic retries.
- The shared failure result now carries `status` (`null` when no response was
  received or no request was sent) and `uncertain` (true when the key is
  retained). `submit` now takes a fallback-message function instead of a label.
  The hooks pass the same text as before (`Request failed with status N.` and
  `Upload failed with status N.`), so their messages are unchanged.
- **Fingerprints:**
  - Decision: the method, the path (which carries the proposal id) and the
    full body, including `expected_version`.
  - Start: the path and `{encounter_id}`.
  - Resume: the path and body, plus the client-side `review_round`
    (`regenerationAttempt`). The resume body has no draft version, so without
    the round the same rejection reason on the next draft would match an
    unresolved earlier entry and get a replay instead of a new regeneration.
    The round is not sent to the backend.
- **Concurrency:**
  - The workflow handlers check `submitter.busy` synchronously, together with
    their existing `loading`/`pending` guard, so a second activation in the
    same tick is ignored.
  - `ClinicalProposals` keeps its existing synchronous `inFlight` ref.
  - The submitter's in-flight sharing remains as a second layer.
- **Preserved behaviour:**
  - authorization (backend only; the props `canDecide`/`canReject` are
    unchanged);
  - `expected_version` and stale-version detection
    ("decided by another request" leads to the stale notice);
  - workflow transitions (`router.refresh()` only after confirmed success;
    the reject form closes only after success);
  - HTTP failure messages: backend `message`, otherwise "Failed to start the
    workflow." or "The decision could not be applied.";
  - a backend 500 on a decision still shows "Your decision was not saved."
- **Changed copy (honesty of uncertain outcomes):**
  - A dropped connection, an unreadable 2xx body, or a 408/409-in-progress/429
    on a decision now shows "Your decision may have been saved, but the
    response was lost. Submit the same decision again to confirm it - it will
    not be recorded twice." The previous text was "Your decision was not
    saved."
  - The workflow components now show the shared `AMBIGUOUS_TRANSPORT_MESSAGE`
    ("Network error. Your request may have been saved. Submit again without
    changes to retry safely."). The previous text was "Network error. Please
    check your connection and try again."

**Changed files.**

- `frontend/lib/idempotent-submission.ts` — `SubmissionFailure` with `status`
  and `uncertain`; `submit` takes `fallbackMessage(status)`; `notSent` helper.
- `frontend/lib/use-json-mutation.ts`, `frontend/lib/use-upload-mutation.ts` —
  pass the fallback function (same text).
- `frontend/components/proposals/ClinicalProposals.tsx` — the decision POST
  goes through the submitter; uncertain-outcome copy added.
- `frontend/components/workflow/WorkflowStartButton.tsx`,
  `frontend/components/workflow/WorkflowReviewActions.tsx` — use the
  submitter, `busy` guard, and review round in the resume fingerprint; the
  doc comments now describe the real behaviour.
- `frontend/tests/idempotent-submission.test.tsx` — limit tests updated for
  the new failure shape. One test added: a transport failure is uncertain with
  no status, and the caller's fallback is used.
- `frontend/tests/direct-fetch-idempotency.test.tsx` — **new**, 16 tests
  against a simulated backend with `IdempotencyService` replay rules and each
  endpoint's domain conflict:
  - **Decision (4):**
    - lost response: same key, one record, no false stale notice;
    - changed decision: new key, and the version check still returns the
      stale notice;
    - two activations in the same tick: one request;
    - next decision after a confirmed one: new key.
  - **Start (5):**
    - lost response: same key, one workflow;
    - different encounter: new key;
    - two activations in the same tick: one request;
    - after a confirmed start: new key, and the backend's "already exists"
      is shown rather than a replay;
    - fallback message kept for an unreadable 502.
  - **Resume (7):**
    - lost regenerate: same key, one regeneration;
    - lost approve: replay, not a 409;
    - changed reason: new key, no key-reuse 409;
    - two approve activations in the same tick: one request;
    - same reason on the next draft after a confirmed regeneration: new key;
    - same reason on the next draft after an **unconfirmed** regeneration:
      new key;
    - fallback message kept for an unreadable 502.
- `docs/implementation-progress.md` — this section.

The existing `tests/clinical-proposals.test.tsx` passes unchanged, including
the stale-version, 500 "was not saved" and no-browser-storage tests.

**Commands and results** (run from `frontend`; all **mocked**):

| Command | Result |
| --- | --- |
| `npm.cmd test -- --pool=threads --maxWorkers=2 tests/direct-fetch-idempotency.test.tsx tests/clinical-proposals.test.tsx tests/idempotent-submission.test.tsx` | **Passed:** 3 files, 80 tests |
| Mutation run 1 (temporary): fresh key per decision attempt; fresh key per start attempt; `review_round` fixed at 0 | **Failed as intended:** 3 failed (decision lost-response; start lost-response; resume same-reason-after-unconfirmed), 13 passed |
| Mutation run 2 (temporary): new submitter per start click; fresh key per resume attempt | **Failed as intended:** 4 failed (start lost-response; start same-tick; resume lost regenerate; resume lost approve), 12 passed |
| Mutation run 3 (temporary): key not cleared after success | **Failed as intended:** 1 failed (start new-key-after-success), 15 passed |
| Mutations reverted | No `MF04_MUTATION` marker remains |
| `npm.cmd test -- --pool=threads --maxWorkers=2` | **Passed:** 8 files, 120 tests |
| `npm.cmd run type-check` | **Passed** (exit 0) |
| `npm.cmd run lint` | **Passed** (exit 0) |
| `npm.cmd run build` | **Passed** (exit 0). `next-env.d.ts` was rewritten by the build and restored from a copy taken before it. |
| Browser → Next.js proxy → FastAPI → PostgreSQL decision, start and resume replay | **Pending (blocked):** protected PostgreSQL `127.0.0.1:5543` unavailable. Not run. |

**Limitations and remaining risks.**

- **Real-stack verification is pending.** This task did not inspect whether
  the LangGraph checkpoint, the workflow rows and the idempotency record
  commit atomically. Replay after a mid-operation failure has not been checked
  against PostgreSQL.
- **No recovery across reload or remount** (unchanged). After a reload, a
  retry gets a fresh key. The domain checks still stop duplicate decisions
  (version check), starts (one workflow per encounter) and approve/reject
  (state check). **Reject-and-regenerate has no such check**, so a retry
  after a reload, following an unconfirmed regeneration, can regenerate
  again.
- **The review round depends on props.** If `router.refresh()` does not
  deliver a new `regenerationAttempt`, the same reason on the next draft
  reuses the earlier key and receives a replay. An unresolved entry from an
  earlier round stays in the map, counting toward the limit of 8, until the
  component remounts.
- **Decision retry needs identical text.** The dialog still closes on
  failure and does not keep the reason or modification text (preserved
  behaviour). If the text differs, a new key is used and the version check
  returns the stale notice; a duplicate decision is still not possible.
- **Proxy-level 5xx.** If the proxy returns a 5xx after the backend has
  committed (for example, the backend connection drops), the decision UI
  shows "Your decision was not saved." The key is kept, so retrying the same
  decision replays the saved one.
- No client request timeout (MF-25). Workflow start can run for a long time
  (draft generation). A retry while the first request is still running gets
  `idempotency_key_replay_in_progress` and keeps the key.

**Not done (out of scope):** MF-03 and any other finding.

### MF-04 backend transaction boundary investigation (21 October 2026)

**Status:** Investigation only. No backend production code was changed.
**MF-04 status:** Frontend implementation complete; backend
transaction/recovery verification pending.

The frontend reuses a key correctly. The findings below show that, for
workflow resume and regeneration, the backend does **not** always give a
correct result to a same-key retry. Exactly-once execution and atomicity are
**not** claimed for any workflow path.

#### Production call path (traced in code)

1. `POST /api/v1/workflows` and `POST /api/v1/workflows/{id}/resume`
   (`endpoints/workflows.py`) call `run_idempotent`, which calls
   `IdempotencyService.run`.
2. `IdempotencyService` and `WorkflowOrchestrationService` receive the
   **same** request `Session`: both depend on `get_db`, and FastAPI caches a
   dependency once per request. The harness below confirms this with real
   FastAPI dependency resolution.
3. `IdempotencyService.run` performs these steps:
   - It calls `authorize()`.
   - `create_placeholder` inserts and flushes the key row with a null
     response, inside the open transaction.
   - It calls `operation()`.
   - `store_response` writes the response with an UPDATE and flush.
   - It calls `session.commit()`.

   Its docstring requires the operation to run **without committing**.
4. `start_workflow`:
   - takes the advisory lock;
   - calls `runtime.start` (the graph runs; its checkpoints are written);
   - writes the revision and audit events (pending);
   - returns. It **does not commit**.
5. `resume_workflow` (approve or reject):
   - takes the advisory lock and runs its checks;
   - on approve, `_persist_approved_draft` writes the document (pending) and
     calls `runtime.update_state` (a checkpoint write);
   - calls `runtime.resume` (checkpoint writes);
   - writes the audit events (pending);
   - **calls `session.commit()`**, then `_build_public`.
6. `_regenerate_draft`:
   - writes the "requested" audit (pending) and runs the model call;
   - writes the revision and the "completed" audit (pending);
   - **calls `session.commit()`**, then `_safe_get_state` and
     `_build_public`.
   - At the limit, it records the audit, **calls `session.commit()`**, then
     raises `WorkflowRegenerationLimitReachedError`.
   - It writes **no** checkpoint.
7. The checkpointer is a `PostgresSaver` on its own psycopg `ConnectionPool`
   with `autocommit=True` (`GraphRuntime.create`). Checkpoint writes are not
   in the SQLAlchemy transaction.
8. Only the two HTTP endpoints call `start_workflow` and `resume_workflow`
   (grep). The comment above the commit in `resume_workflow` says resume is
   kept out of the idempotency wrapper. This is out of date: the endpoint
   wraps it.
9. No code expires, cleans up or deletes idempotency rows (grep).
10. For comparison, the clinical-proposal decision path
    (`ClinicalProposalService`) does not commit; `IdempotencyService` owns
    its single commit. This is code reading only; it was not fault-injected.

**Commit sequence per request (confirmed by the harness):**

- Start: `advisory_lock, commit`. One commit; the placeholder, revision,
  audits and stored response go together.
- Resume (approve, reject, regenerate): `advisory_lock, commit, commit`.
  The first commit contains the placeholder with a **null response**
  together with the domain rows. The second commit contains only the stored
  response.

#### Fault-injection method

New file: `backend/tests/test_workflow_transaction_faults.py` (13 tests).

**What is real:**

- FastAPI routing, dependency resolution and per-request caching;
- the exception handlers and correlation middleware;
- `workflows.router`, `run_idempotent` and `IdempotencyService.run`;
- `WorkflowOrchestrationService.start_workflow`, `resume_workflow`,
  `_regenerate_draft`, `get_workflow` and its compensations;
- `RegenerationPolicy`.

**What is fake:**

- `Session`: writes are pending until `commit()`; `rollback()` and `close()`
  discard them.
- The idempotency repository: a unique `(key, endpoint)` that raises
  `IntegrityError`.
- The audit, revision, clinical-document, encounter and intake
  collaborators: they write to the fake session.
- `GraphRuntime`: the checkpoint store is durable at once. There is no graph,
  model or provider.

**Fault points:**

- **Fault 1:** `store_response` raises after the operation has returned.
  This stands in for a crash or lost connection between the operation and
  the stored response.
- **Fault 2:** the audit write right after the checkpoint write raises.
  This stands in for any failure after checkpoint persistence and before the
  application commit.

**Harness sensitivity.** I temporarily removed the internal commit in
`resume_workflow`. Exactly the 4 approve/reject tests that depend on it
failed (2 commit-order tests and 2 stuck-key tests); the 9 others still
passed. The change was reverted, and no probe marker remains.

#### Findings confirmed in application code (harness, mocked database)

**Fault 1: workflow change committed, response not stored.**

- **Approve and reject.** The key row, the document (approve), the audit
  events and the advanced checkpoint are all durable, with a null response.
  - Every same-key retry returns **409
    `idempotency_key_replay_in_progress` permanently** (3 retries checked).
  - The frontend treats that as uncertain and keeps the key, so the user is
    stuck until a remount.
  - A fresh key gets 409 `workflow_not_resumable`. No duplicate document is
    created.
- **Reject-and-regenerate.** The revision (attempt 1) is durable and the key
  is stuck in the same way.
  - A fresh key (for example, after a reload) **regenerates again**: a third
    model call and revision attempt 2.
  - No domain check stops this, because the review interrupt stays open and
    the revision CAS reads the new latest revision.
- **Start.** Nothing in SQL is durable (start has one commit), but the
  checkpoint exists.
  - A same-key retry gets 409 `workflow_already_exists` instead of the
    original 201, so the frontend shows "already exists" for a start that
    worked.
  - A later read compensates the missing revision. The `workflow_started`
    and `workflow_draft_generated` audit events are lost.

**Fault 2: checkpoint persisted, application transaction not committed.**

- **Approve.** The checkpoint shows the workflow completed with
  `human_review_decision=approve`, and its `clinical_document_id` points to a
  document whose insert was rolled back.
  - A same-key retry gets 409 `workflow_not_resumable`, a definitive
    response, so the frontend clears the key.
  - The assigned doctor's next read re-creates the document
    (`_needs_compensating_persist`).
  - The `workflow_human_review_decided` audit event is never recorded.
- **Reject (terminate).** The checkpoint is rejected and the retry gets 409
  `workflow_not_resumable`. The `workflow_human_review_decided` and
  `workflow_rejected` audit events are lost.
- **Start.** The retry gets 409 `workflow_already_exists`.
- **Regenerate.** It writes no checkpoint, so the failure rolls back every
  effect: no revision and no key row. A same-key retry runs the regeneration
  again (one more model call, which costs money with a real provider) and
  commits exactly one revision.

**Definitive error after the internal commit.**

- At the regeneration limit, the request commits the key row (null
  response) and the limit audit, then returns 409
  `workflow_regeneration_limit_reached`.
- A same-key retry then gets `idempotency_key_replay_in_progress` instead of
  the limit error, permanently.

**From code reading only (not executed).** After the internal commit,
`_build_public` and `_safe_get_state` can still raise. For example, a
checkpoint read failure becomes a `WorkflowExecutionError`. That opens the
same stuck-key window as fault 1, with no crash needed.

#### Database assumptions that remain untested

None of the following has been run against PostgreSQL. The protected
database `127.0.0.1:5543` is unreachable (checked: TCP connection failed).

- `flush()` followed by the internal `commit()` makes the placeholder durable
  with NULL response columns; `rollback()` and `close()` discard pending rows.
  This is SQLAlchemy's documented behaviour, modelled by the fake.
- `PostgresSaver` checkpoint writes on the autocommit pool stay durable after
  the SQLAlchemy transaction rolls back, and each `invoke` and `update_state`
  commits its own writes. A failing `invoke` may also leave partial
  checkpoints from earlier nodes; the fake writes one checkpoint per call.
- `pg_advisory_xact_lock` is released at the **internal** commit, so a
  concurrent resume can run before the response is stored. The harness
  does not model locking.
- How concurrent same-key `INSERT`s behave on the unique index: whether the
  second waits or fails, and what it sees afterwards.
- Real crash timing: process kill or connection loss during the second
  commit. The harness raises exceptions instead.

#### Minimal remediation proposal (not implemented)

1. **Single commit owner on the idempotent path.** `resume_workflow` and
   `_regenerate_draft` would leave the commit to `IdempotencyService`, as its
   docstring already requires. Their only callers are the two endpoints
   (confirmed by grep), and `IdempotencyService.run` already commits after
   the operation when no key is sent, so the commit moves later in the same
   transaction instead of being removed.
   - The advisory lock is then held until the response is stored. This
     extends it only by `_build_public` plus one UPDATE.
   - The out-of-date comment would be corrected.
   - The harness tests for fault 1 and the commit sequence would be inverted
     to expect a replay, which is the intended behaviour.
   - This is a deliberate ownership change, not a mechanical removal. It
     must be checked against the real PostgreSQL lock and checkpoint
     behaviour.
2. **Regeneration-limit audit.** Record the limit-reached audit in its own
   short transaction, through a separate session, before raising. The
   refusal stays audited and no null-response key row is committed. This
   keeps the invariant "a committed key row always has a response".
3. **Existing stuck rows.** Rows committed with a null response before the
   fix stay stuck, because nothing expires them. Proposal: a read-only
   operator report of null-response rows on workflow endpoints. Deleting
   them would let a same-key retry run again (regeneration duplicates), so
   it needs a separate, authorized decision. No migration is proposed.
4. **Checkpoint/SQL split (fault 2).** This cannot be made atomic without a
   checkpoint-storage redesign, which is out of scope. The smallest
   converging option needs a design decision:
   - record the request's idempotency key in checkpoint state before
     `runtime.start` or `runtime.resume`;
   - when a same-key retry finds the checkpoint already advanced with that
     key and the same decision, return the current workflow as success, run
     the existing compensations, and record the missing audit events.

   Until then: approve and reject retries conflict (definitive 409); start
   retries report "already exists"; the revision and approved document are
   compensated on read; the audit events are not.
5. **Real-stack verification after any change.** Against the protected
   database only, through the guarded runner:
   - a kill between the two commits;
   - advisory-lock release timing;
   - checkpoint durability after an SQL rollback;
   - concurrent same-key inserts.

#### Proposal decision message correction (frontend)

- **Change.** `ClinicalProposals` now shows the "may have been saved" message
  for **every** failure the submitter marks `uncertain`, **including 5xx**.
  The new copy is: "Your decision may have been saved, but this could not be
  confirmed. Submit the same decision again to confirm it - it will not be
  recorded twice." This supersedes follow-up 3, where a 5xx showed "Your
  decision was not saved."
- **Definitive outcomes are unchanged:**
  - a 409 `concurrent_modification` shows the stale notice;
  - other cleared 4xx responses show "Your decision was not saved.";
  - refusals with no request sent show the submitter's message.
- **Regression** in `frontend/tests/direct-fetch-idempotency.test.tsx`
  (13 new cases):
  - **Uncertain (9 cases):** 500 with a body, 502 with an unreadable body,
    503, 504, 408, 429, 409 replay-in-progress, 200 with an unreadable body,
    and a dropped connection. Each shows "may have been saved", never "was
    not saved", and the retry reuses the key.
  - **Definitive (3 cases):** 403, 404 and 422. Each keeps "Your decision
    was not saved.", and the next attempt uses a new key.
  - **Stale (1 case):** a 409 `concurrent_modification` keeps the stale
    notice.
- `frontend/tests/clinical-proposals.test.tsx`: the "does not render a
  proposal as decided when the request fails" case asserted "was not saved"
  for a **500**, which is the behaviour this task corrects. It now uses a
  definitive 403. Its intent (not rendered as decided, definitive message)
  is unchanged.
- **Mutation checks**, temporary and reverted, with no marker remaining:
  - Restoring the old `< 500` condition failed exactly the 4 5xx cases.
  - Showing the uncertain message for every failure failed 7 tests (the 3
    definitive cases, the stale case, the changed-decision test, and 2
    existing clinical-proposals tests).

#### Commands and results

| Command | Result |
| --- | --- |
| `backend: .venv/Scripts/python.exe -m pytest tests/test_workflow_transaction_faults.py --noconftest -p no:cacheprovider -q` | **Passed:** 13 (mocked database and checkpointer) |
| Same, with the internal commit in `resume_workflow` temporarily removed | **Failed as intended:** 4 failed, 9 passed. Reverted. |
| `backend: ruff check` and `ruff format --check` on the new test file | **Passed** |
| `backend: pytest tests/test_workflow_correlation.py --noconftest` | **Blocked:** 11 setup errors; the tests need the database-backed conftest fixtures. Not a code failure. |
| `frontend: npm.cmd test -- --pool=threads --maxWorkers=2` | **Passed:** 8 files, 133 tests |
| `frontend: npm.cmd run type-check` | **Passed** (exit 0) |
| `frontend: npm.cmd run lint` | **Passed** (exit 0) |
| `frontend: npm.cmd run build` | **Passed** (exit 0). `next-env.d.ts` restored from a copy taken before the build. |
| Protected PostgreSQL `127.0.0.1:5543` | **Unreachable.** No database-backed or real-stack test run. |

**Changed files (this section):**

- `backend/tests/test_workflow_transaction_faults.py` (new);
- `frontend/components/proposals/ClinicalProposals.tsx`;
- `frontend/tests/direct-fetch-idempotency.test.tsx`;
- `frontend/tests/clinical-proposals.test.tsx`;
- `docs/implementation-progress.md`.

No backend production file was changed. No migrations, storage resets,
commits, deployments or provider calls were made.

**Next:** decide on remediation items 1, 2 and 4 before MF-03, or
explicitly defer them. MF-03 has not been started.

### MF-04 backend SQL transaction remediation and checkpoint-recovery design (21 October 2026)

**Status:** MF-04 is **not fully resolved**. This task implements remediation
items 1 and 2 (SQL transaction ownership and the regeneration-limit audit)
and records a design for item 4 (checkpoint recovery). Checkpoint recovery is
**not implemented**. All evidence below comes from application tests with
fakes. **No PostgreSQL evidence exists for this change.**

#### Callers and tests inspected before changing the contract

- **Production callers** of `resume_workflow` and `start_workflow`: only the
  two endpoints in `app/api/v1/endpoints/workflows.py`. Both call through
  `run_idempotent`, which calls `IdempotencyService.run` on the same request
  session (one `get_db` session per request). `IdempotencyService.run`
  already commits after the operation, with or without a key.
- **Other references:** `app/dependencies/orchestration.py` (construction
  only) and three test modules:
  - `tests/test_orchestration_concurrency.py` (database-backed; calls
    `resume_workflow` directly from threads);
  - `tests/test_workflow_action_concurrency.py` (database-backed; calls
    `resume_workflow` directly to set up an approved workflow);
  - `tests/test_workflow_transaction_faults.py` (fakes).
- **Phase 12 connected tests** use HTTP only. Their limit check,
  `reject(..., allow_limit_audit=True)`, expects exactly one new audit row
  and no other table change. The new behaviour gives the same result.
- **Unchanged commits:**
  - `get_workflow` and `list_revisions` keep their own commits. They are
    read paths that persist compensations; they are not idempotent
    mutations.
  - `start_workflow` had no internal commit and is unchanged.

#### Implementation

`backend/app/services/workflow_orchestration_service.py`:

1. **Commit ownership.**
   - **Removed** the `session.commit()` at the end of `resume_workflow`
     (approve and reject-to-terminate) and at the end of `_regenerate_draft`
     (reject-to-regenerate).
   - **New owner:** the caller. Over HTTP, `IdempotencyService.run` commits
     these writes in one transaction: the domain rows, the audit events, the
     stored replay response, and the end of the advisory lock.
   - **Direct callers** (tests, scripts) must commit or roll back
     themselves. The class docstring now states this contract.
2. **Locking.**
   - `pg_advisory_xact_lock` stays transaction-scoped. The caller's commit or
     rollback now releases it.
   - A same-key or same-workflow request therefore sees the resume only when
     its response can be replayed.
   - The lock is held slightly longer than before: by `_build_public` plus
     one UPDATE. The regeneration model call was already inside the lock.
3. **Regeneration-limit audit.**
   - `WORKFLOW_REGENERATION_LIMIT_REACHED` is now recorded by
     `_record_audit_in_own_transaction`. This uses a separate short session,
     from `app.db.session.SessionLocal` by default or from the new optional
     constructor argument `audit_session_factory`. It commits only that
     audit event, then the method raises.
   - The request transaction, including the idempotency reservation, rolls
     back when the session closes. No key row stays behind, so a same-key
     retry is evaluated again (and refused and audited again).
   - **Fail closed:** if the audit commit fails, the audit session rolls back
     and the error propagates (HTTP 500). The refusal is never reported
     without its audit.
   - **Contracts kept:**
     - Authorization still runs before the limit check (assigned doctor
       only).
     - The audit uses the same actor, entity, action and metadata as before.
     - `correlation_id` is still the workflow's original correlation id,
       taken from checkpoint state.
4. **Direct callers in the database-backed tests.** Each direct
   `resume_workflow` call now has an explicit `session.commit()`:
   - two threads in `test_orchestration_concurrency.py`;
   - `_approved_workflow` in `test_workflow_action_concurrency.py`.

   This keeps their original intent: each thread is one committed
   transaction that releases the lock. These tests were **not run** (they
   need the database).

#### Focused fault regressions (fakes; `tests/test_workflow_transaction_faults.py`)

The harness uses the real FastAPI router, `run_idempotent`,
`IdempotencyService` and `WorkflowOrchestrationService`. The session,
repositories, collaborators and `GraphRuntime` are fakes.

**Corrected behaviour (15 tests):**

- **Successful operations store the replay response at the intended
  boundary.** Approve, reject and regenerate each give the session event
  sequence `advisory_lock`, `commit`, with exactly one commit. The stored row
  has status 200 and a body. No null-response row remains. A same-key replay
  returns the identical response and only rolls back. Without a key, each
  decision still commits once.
- **Failed SQL work leaves no committed empty reservation:**
  - a fault in `create_document` (before any checkpoint write);
  - a fault in `store_response` after regeneration;
  - a fault before the regeneration-requested audit.

  Each rolls back fully. A same-key retry then completes once, and the
  replay makes no further model call.
- **Regeneration-limit failures do not strand a key.**
  - The limit refusal leaves no key row. The request session shows
    `advisory_lock`, `rollback`. The separate audit session shows one
    `commit`.
  - The audit's actor, entity, correlation id, `generation_attempt` and
    maximum are checked.
  - A same-key retry is refused and audited again, with no extra
    generation.
  - If the audit commit fails, the response is 500, no key row remains, and
    the audit session rolls back. After the fault clears, the retry gets the
    limit error and the audit.
- **Existing rules remain:**
  - Approve creates one document and links the revision. It records the
    STARTED, HUMAN_REVIEW_DECIDED and COMPLETED audits.
  - Reject creates no document and records REJECTED.
  - Regenerate creates attempt 1 and records the REQUESTED and COMPLETED
    audits.
  - A missing rejection reason gives `workflow_rejection_reason_required`.
  - Only the assigned doctor may approve or regenerate (403). A refusal
    leaves no key row and opens no audit session.
- Start still commits once and replays identically.

**Unresolved checkpoint/application split (7 tests).** These are named
`test_unresolved_*` under a labelled section. They pin current unsafe
behaviour so that the gap stays visible; they do not accept it as correct.

- Approve or reject with a fault in `store_response` or the decided audit:
  - no SQL work and no empty key row remain;
  - **but** the checkpoint has advanced, and the retry gets a definitive 409
    `workflow_not_resumable`;
  - the decided audit is lost.
- A failed approval leaves a dangling `clinical_document_id` in the
  checkpoint until a read compensates it.
- A start with a fault in `store_response` or the STARTED audit: the retry
  gets `workflow_already_exists`. A read compensates the revision.
  WORKFLOW_STARTED is lost.

I did not register a custom pytest marker, because that would mean a config
change outside this scope. The labels are the test names and a section
comment.

**Mutation checks** (temporary, reverted; no marker remains):

| Mutation | Result |
| --- | --- |
| Restore the commit in `resume_workflow` | 6 failed: single-commit (approve, reject), no-key (approve, reject), and the two `store_response` split cases. These now find a stranded empty reservation. |
| Restore the commit in `_regenerate_draft` | 3 failed: single-commit (regenerate), no-key (regenerate), and the failure-after-regeneration retry. |
| Restore the old limit path (audit on the request session, then commit) | 2 failed: both limit tests. |
| Audit on the request session without a commit (audit lost on rollback) | 2 failed: both limit tests. |

#### Commands and results

Run from `backend`. Commands are listed exactly.

| Evidence type | Command | Result |
| --- | --- | --- |
| Application (fakes) | `.venv/Scripts/python.exe -m pytest tests/test_workflow_transaction_faults.py --noconftest -p no:cacheprovider -q` | **Passed:** 22 tests |
| Application (fakes) | The same command, under each mutation above | **Failed as intended**, then reverted. Final rerun: 22 passed. |
| Lint | `.venv/Scripts/python.exe -m ruff check app/services/workflow_orchestration_service.py tests/test_workflow_transaction_faults.py tests/test_orchestration_concurrency.py tests/test_workflow_action_concurrency.py` | **Passed** |
| Format | `.venv/Scripts/python.exe -m ruff format --check` (same 4 files) | **Passed** after `ruff format tests/test_workflow_transaction_faults.py` (blank lines left by the removed marker) |
| Import only | `.venv/Scripts/python.exe -m pytest tests/test_orchestration_concurrency.py tests/test_workflow_action_concurrency.py --noconftest -p no:cacheprovider --collect-only -q` | **5 collected.** Not executed. |
| Types | `.venv/Scripts/python.exe -m mypy app/services/workflow_orchestration_service.py` | **Not run:** mypy is not installed in the venv. I did not install it. |
| PostgreSQL | none | **No PostgreSQL test was run.** The protected database was not accessed. |

**Pending real-database checks.** These use the protected database only,
through the guarded runner, with authorization:

- the two concurrency modules above, with the new caller commits;
- the advisory lock held until the caller's commit, and released on
  rollback;
- concurrent same-key inserts waiting on the unique index until the first
  transaction commits, then replaying;
- the separate limit-audit connection while the request connection holds
  the advisory lock and an uncommitted key row, including pool exhaustion
  under load;
- the Phase 12 connected limit check and the Phase 7 workflow tests;
- a process kill between the checkpoint write and the SQL commit, and
  checkpoint durability after an SQL rollback.

#### Checkpoint recovery design (design only, not implemented)

This design supersedes remediation item 4 above. **A checkpointed key alone
is not sufficient**, for these reasons:

- The key is client-chosen. The key row stores no actor.
- The backend fingerprint covers only `{decision, rejection_reason,
  regenerate}`. The frontend's `review_round` is in its local fingerprint
  only and is not sent to the backend.
- A key match cannot prove that this actor made this decision in this
  review round.
- Requests without a key need a definite answer as well.

**1. Failure windows and independently committed state**

These systems commit independently of the request's SQL transaction:

- the LangGraph checkpoint store (psycopg pool, `autocommit=True`);
- the limit-refusal audit (its own session, by design);
- model-provider calls (cost and side effects);
- logs and telemetry.

| Window | Committed state after the failure | Current retry result |
| --- | --- | --- |
| Start: after `runtime.start`, before the SQL commit | The checkpoint has the paused workflow and draft. Revision 0, WORKFLOW_STARTED and the key row are rolled back. | `workflow_already_exists`. A read compensates revision 0. WORKFLOW_STARTED is lost. |
| Approve: after `runtime.resume` (and `update_state` with the document id), before the SQL commit | The checkpoint shows the workflow completed and approved, with a document id. The document, revision link, audits and key row are rolled back. | 409 `workflow_not_resumable`. A read by the assigned doctor creates the document; no decided or completed audit is created. |
| Reject-to-terminate: after `runtime.resume`, before the SQL commit | The checkpoint shows the workflow rejected. The audits and key row are rolled back. | 409 `workflow_not_resumable`. The REJECTED audit is lost. |
| Reject-to-regenerate: any point | No checkpoint write. A model call may have run. | Fully transactional now. A retry repeats the model call (cost, not inconsistency). |
| Read compensation: after `update_state`, before the read's commit | The checkpoint points at a document that was rolled back. | The next read compensates again. |
| Inside `runtime.resume` (graph super-steps) | Partial graph progress is possible. | Untested. |

**2. Operation identity**

A recoverable resume operation is identified by all of these fields:

- **actor:** the authenticated user id;
- **endpoint:** `resume` or `start`;
- **workflow:** the workflow id (for start, the encounter id);
- **payload:** the canonical decision, rejection reason and regenerate flag;
- **review round:** the paused interrupt being answered, meaning the latest
  revision id and `generation_attempt` shown to the reviewer.

The checkpoint transition must record this identity, in graph state, in the
same checkpoint write that advances the workflow. For an HTTP request with a
key, it must also record the key, stored as a hash. Today the backend does
not receive the review round. It needs an explicit expected-revision field
in the request, which is an API contract change that must be decided
separately.

**3. Distinguishing an applied action from a new action**

On a resume request against a workflow that is no longer waiting:

1. Read the identity recorded by the checkpoint transition.
2. **Applied, SQL not finalized:** every identity field matches, the key
   hash matches, and the SQL facts for that transition are missing. Then
   reconcile, as in point 4.
3. **Applied and finalized:** the facts exist and the key row has a
   response. The normal replay path handles this.
4. **New action:** any field differs (another actor, decision, reason or
   round), or no key was sent. Then return the definitive 409, as today.
   Do not reconcile, and do not record an audit on the retrier's behalf.
5. **Older checkpoints** without recorded identity are never reconciled.

**4. Reconciliation**

Reconciliation runs in one SQL transaction, under the workflow advisory
lock, and stores the response under the key in that transaction:

- **Documents:** approve gives at most one clinical document per approved
  revision. Reuse an existing document; otherwise create one from the
  approved revision's content. Verify that the content matches the
  checkpoint draft, and refuse on a mismatch. Never call the model.
- **Revisions:** link the approved revision to the document if it is not
  linked. Never create a new revision during reconciliation, except
  revision 0 for start, as the read compensation already does.
- **Audit records:**
  - Record only the missing events (HUMAN_REVIEW_DECIDED, COMPLETED,
    REJECTED, STARTED).
  - Check existence first by workflow id and action, so that no audit is
    duplicated.
  - The actor is the recorded original actor.
  - `correlation_id` is the original one, with the retry's correlation id
    and `reconciled: true` in the metadata.
- **Responses:** build the current public workflow and store it as the
  key's response. Later retries then replay normally.

**5. Concurrency, authorization and restart**

- **Concurrency:**
  - Reconciliation and resume share the workflow advisory lock. The
    same-key unique index serializes duplicate requests.
  - The read-path compensation in `get_workflow` does not take the lock
    today, so it can race with resume or reconciliation. It must take the
    same lock, or call the same reconciliation function.
- **Authorization:**
  - `authorize_resume` runs again for every retry.
  - Reconciliation also requires the retrier to be the recorded actor and
    still the assigned doctor. Otherwise it is refused without side
    effects, so reconciliation cannot widen access.
- **Restart:**
  - Recovery is lazy. It runs on a matching retry, and optionally behind an
    operator-triggered read-only report.
  - No background job repairs state automatically.
  - A crash during reconciliation rolls back; the next matching retry
    repeats it.
- **Not in scope:** a SQL intent table or outbox (needs a migration) and
  moving checkpoint storage into the SQL transaction (a checkpoint-storage
  redesign).

#### Existing stuck reservations: read-only inspection proposal (not executed)

Rows committed with a null response before this fix stay stuck. A same-key
retry gets 409 `idempotency_key_replay_in_progress` forever. **Do not delete,
expire, replay or repair them.** Deleting a row would let a same-key retry run
again, which could duplicate a regeneration.

Proposed inspection, which needs explicit authorization naming the target
database:

- Use a read-only role, or a read-only transaction with a short statement
  timeout.
- Output aggregates only. Do not select `idempotency_key`,
  `request_fingerprint` or `response_body`.

```sql
BEGIN TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY;
SET LOCAL statement_timeout = '5s';
SELECT
  CASE
    WHEN endpoint = 'POST /api/v1/workflows' THEN 'workflow_start'
    WHEN endpoint LIKE 'POST /api/v1/workflows/%/resume' THEN 'workflow_resume'
    ELSE 'other'
  END AS endpoint_kind,
  count(*) AS null_response_rows,
  min(created_at) AS oldest,
  max(created_at) AS newest
FROM idempotency_keys
WHERE response_status_code IS NULL OR response_body IS NULL
GROUP BY 1;
ROLLBACK;
```

- **Interpretation:** workflow rows created before this fix are the
  defect's footprint. Recent rows on any endpoint can be in-flight requests.
- **Optional follow-up**, if separately authorized: list the workflow ids
  from the resume endpoints and compare them with the read-only checkpoint
  state.
- Any remediation of the rows found needs its own decision. This task did
  not access or change preserved storage.

#### Remaining recovery risks

- **Checkpoint/SQL split (open):**
  - start, approve and reject-to-terminate can leave an advanced checkpoint
    with no SQL facts;
  - retries get a definitive 409;
  - decided, completed, rejected and started audits can be lost.
- Read compensation creates documents without an audit, without the lock,
  and with a checkpoint write before its SQL commit.
- **Backend identity gap:** a key row stores no actor, and the backend
  fingerprint has no review round.
- The limit-refusal audit needs a second database connection. Its behaviour
  under pool pressure is untested.
- Same-key waits now last for the whole operation, including the
  regeneration model call. This is the intended serialization, but timeout
  behaviour is untested.
- Stuck rows from before the fix remain, by instruction.
- **No PostgreSQL evidence:** every result above is from fakes.

**Changed files (this section):**

- `backend/app/services/workflow_orchestration_service.py`;
- `backend/tests/test_workflow_transaction_faults.py`;
- `backend/tests/test_orchestration_concurrency.py`;
- `backend/tests/test_workflow_action_concurrency.py`;
- `docs/implementation-progress.md`.

No migrations, storage resets, commits, deployments or provider calls were
made. MF-04 remains open. MF-03 has not been started.

## 2 November 2026 audit and MF-26 startup cleanup

Fresh selected checks: 519 backend tests (431 + 88) and 133 frontend tests passed. TypeScript, final ESLint rerun and production build passed. The initial lint directory-race error was audit setup noise and is retained in the report. No full-stack acceptance is claimed.

MF-26: reproduced RAG cleanup omission after graph startup failure. Updated app/main.py to use ExitStack for staged cleanup; added three isolated cases in tests/test_startup_cleanup.py. Targeted tests, Ruff lint and formatting passed. No API, schema, credential or model change.

Started only the existing mediflow-phase12-test-pg, mediflow-qdrant and mediflow-elasticsearch containers after checking images, port bindings and mounts. Existing volumes retained. Frontend production server started on 127.0.0.1:3000; login rendering and unauthenticated dashboard redirect verified in browser.

New blocker MF-45: PostgreSQL 16.15 and expected Alembic head respond, but public.idempotency_keys is absent (no same-named table in other schemas). Guarded connected preflight refuses execution. Read-only inspection only; no repair, migration or reset. Authoritative schema recovery requires an explicit plan.

MF-04 checkpoint/application recovery remains open. MF-03 baseline remains missing. No paid provider calls, commits or deployments. Reports and exact evidence are under audit/2026-11-02.

## 2 November 2026 MF-45 diagnosis and MF-03 baseline

MF-45: read-only diagnosis expanded the original finding: all 22 expected application tables are missing, while Alembic/checkpoint tables remain. Intended container and labelled volume identified. Three historical manifests show all 22 tables before/after their runs; checksums are not backups. No verified restore backup identified in inspected locations. Local backend/.pgdata is PostgreSQL 17, not this PostgreSQL 16 volume. See docs/mf45-storage-recovery-plan.md for evidence, bounded search, unproven cause hypothesis and concrete isolated-restore/rebuild decision. No table recreation, migration, reservation deletion or original-data writes.

MF-03: candidate generated with the supported CLI, reviewed and compared, then published byte-for-byte as mediflow_ai_eval-1.4.0.json. Default regression now exits 0 with comparable=true, acceptance_changed=false, gating_regressed=false, no introduced/reintroduced failures. All 54 informational signatures remain. Config/dataset/known-failure hashes unchanged. New CLI/default baseline regression test passes. Related suite: 86 passed, 1 existing source-scan guard failure on pre-existing credential-redaction code; not suppressed or fixed out of scope. See docs/mf03-baseline-review.md. New diagnostic uses a typed dataclass, explicit read-only transaction/timeout and minimized output; new Python files pass Ruff lint/format. No provider calls or commits.

## 2 November 2026: approved backup investigation, clean activation and dependency security

The user approved Option 1: preserve the damaged volume and validate a backup
in isolation. The earlier separate synthetic rebuild had completed before that
directive arrived; it was stopped and its DATABASE_URL change was reversed
while backup investigation proceeded. No synthetic operation ran against the
damaged volume.

Snapshot: stopped `mediflow-phase12-test-pg`, archived its complete volume with
the source mounted read-only, read back the archive and verified SHA-256
`33e631e8047dac1ba4d687dde1e6661db373fbb307a6517b0ca19b23af2f4914`.
Archive is outside Git under `.codex/mediflow-backups/20261102T060312Z`.
Restoring it to a new volume on port 5547 booted successfully. Original volume
remains stopped; no original DDL, reset, migration or new data generation.

Backup search: scanned local user project/backup locations and all 16 Docker
volumes. Older physical clusters have different system identifiers. The newest
demo candidate was cloned read-only into an isolated server on port 5546. Its
22 application tables, Alembic head, ORM schema comparison and own workflow
references passed. It was rejected for original-record recovery: none of the
damaged snapshot's 1,633 distinct patient or 681 document references resolves
against it. All 1,684 latest root workflows were inspected read-only. Both
inspection containers were stopped afterward; copies remain preserved.

The user confirmed no external backups and then explicitly approved activating
the separate clean database. Container `mediflow-recovery-20261102` is active
on `127.0.0.1:5545/mediflow_recovery`; only backend/.env DATABASE_URL was
changed. It contains the complete migrated schema and synthetic records,
not recovered original records. Credentials are outside Git in
`C:\Users\USER\.codex\mediflow-recovery-20261102\accounts.json`.
Original recovery and guarded port-5543 verification remain blocked. The
protected runner and its restrictions were not changed.

Dependency security:
- Frontend: Next.js and eslint-config-next 16.3.4 -> 16.4.3, plus compatible
  transitive fixes in the npm lockfile. Full audit: 1 critical/6 high/18 moderate
  -> 0 critical/0 high/16 moderate. Production-only audit: zero advisories.
  Remaining moderate dev lint findings are open; no forced ESLint downgrade.
- Backend: 65 scanner advisory entries in 12 packages -> no known advisories
  after compatible patch updates and a tested coordinated framework upgrade.
  FastAPI 0.162.0, Starlette 1.3.1, MCP 1.30.0, Uvicorn 0.54.0, SSE 3.6.0,
  PyJWT 2.15.1, checkpoint-postgres 3.1.3, Pytest 9.2.0 and Pylint 4.1.3.
  Added security constraints and documented their use. Editable application
  source is not audited by pip-audit; it is explicitly skipped by the tool.

Commands/results (complete logs under audit/2026-11-02/evidence):
- `python -m phase12_e2e.freeze_snapshot`, `inspect_recovery_candidate`,
  `restore_frozen_snapshot`, `inventory_backup_volumes`,
  `verify_recovery_candidate`: preservation/inspection completed; candidate
  failed original-reference recovery and was not promoted.
- `npm test -- --pool=threads --maxWorkers=2`: 133 passed. Type-check, lint,
  production build and npm dependency-tree check passed. Build changes to
  next-env.d.ts were restored.
- Backend patch selection: 519 passed. Framework candidate selection: 533
  passed. Final installed environment: same 533 passed; three additional
  isolated MCP contract tests passed. All used --noconftest and disabled pytest
  cache; no legacy database lifecycle was loaded as a pytest plugin.
- `pip install -c constraints-security.txt -e ".[dev]"`, `pip check`: passed.
  Final npm and Python audits recorded above. Ruff lint/format passed on six
  new recovery utilities. Remaining dependency deprecation warnings are
  documented, not suppressed.
- `python -m phase12_e2e.verify_clean_activation`: passed actual HTTP health,
  doctor login, proxy administrator login, authenticated patient page, patient
  creation/replay, and SQL assertions for all 22 tables, migration marker and
  exactly one patient/idempotency record. No workflow generation/provider call.
- Backend runs at 127.0.0.1:8000; updated frontend development server runs at
  127.0.0.1:3000. These are local processes, not a deployment.

Changed files for this follow-up: six new phase12_e2e recovery/verification
utilities; frontend/package.json and package-lock.json; backend/pyproject.toml
and constraints-security.txt; installation command in README.md; checkpoint
driver version in backend/phase12_e2e/README.md; this record; the recovery plan
cross-reference; new docs/mf45-backup-recovery-verification.md and
docs/dependency-security-remediation.md. Existing uncommitted application work
was retained. No commits, production deployment or paid provider calls.

Next: keep the original archive, address the remaining development-tool
moderates, and plan connected workflow verification against an explicitly
approved disposable test environment. Do not claim restored original data,
closed protected-storage acceptance or a complete security audit.

## 2 November 2026: MF-04 backend workflow recovery

Implemented the checkpoint/application transaction fix. Workflow services now
borrow their request session's current psycopg connection through a
GraphRuntime.for_session view. Checkpoints, revisions, documents, audit and
stored replay responses commit/roll back together. Connection lookup is fresh
after rollback; saver fallback cannot commit the outer transaction. No schema
migration or checkpointer setup is performed when binding requests.

Regeneration checkpoints the new draft, feedback, revision and attempt, then
restores its human-review interrupt without generating again. Added
expected_regeneration_attempt to the resume contract and frontend; stale
review requests fail under the workflow lock even with a fresh key. Omitted
tokens mean round zero. Legacy cached fingerprints exclude the newly omitted
field, preserving replay. Historical compensating reads are serialized; the
initial draft audit contains its actual revision ID.

Verification:
- Created only the labelled disposable PostgreSQL target on port 5558, using
  the existing PostgreSQL 16 image. Migrated/setup only that new database.
  `python -m workflow_recovery_tests.check`: **38 real PostgreSQL tests passed**
  (mf04-postgres-final.log / mf04-postgres.xml, exit 0). Cases cover partial
  checkpoint writes, audit/response failures, pre-commit SQL failure and backend
  termination, lost successful-commit acknowledgement, concurrent same/different
  keys, stale rounds, legacy fingerprints, revoked-user replay, independent
  visibility, a separate recovery process, pipeline fallback, latest-draft
  consistency and concurrent historical document repair. Agents were local
  deterministic implementations, with no provider client/calls.
- One additional real PostgreSQL test passed for the independently committed
  regeneration-limit refusal audit: the refusal retained its audit, left the
  checkpoint unchanged and rolled back its replay reservation. See
  mf04-limit.log / mf04-limit.xml. Total distinct PostgreSQL tests: **39**.
- Broader isolated selection: **533 passed** (mf04-unit-final.log). After the
  final compensating-read lock change, the relevant **39-test subset passed**
  again (mf04-focused-final.log); this subset overlaps the 533.
- Frontend: **133 passed**; type-check, ESLint and production build passed
  (mf04-frontend-checks.json). Build changes to next-env.d.ts were restored.
- Ruff lint/format and Pylint error checks passed for changed production code.
  Initial exploratory
  correlation-module selection had 11 missing-fixture errors under noconftest;
  that legacy database-backed suite is not claimed as passing. Initial actual
  checks caught the lost-interrupt defect and test setup mistakes; these were
  corrected without removing or weakening assertions.

Changed files: app/orchestration/runtime.py; workflow_orchestration_service.py;
workflow API endpoints and schema; updated transactional-fake regression tests;
WorkflowReviewActions.tsx and its existing frontend retry tests; new
workflow_recovery_tests package/README; docs/mf04-workflow-recovery.md; this
record and new evidence logs. All earlier uncommitted changes were preserved.

Limits: one committed database result per keyed logical request, not exactly
one provider invocation. A model call can repeat after rollback. Unknown
historical request payloads/replay responses and missing original audits are
not fabricated; those require reviewed reconciliation. Full protected
Phase-12 acceptance remains blocked by MF-45's original missing records.

The fault container was stopped with its volume retained. The damaged
container remains stopped, the approved development database remains on 5545,
and only the task-owned local backend was restarted to load the fix. Live
health/OpenAPI/frontend checks are recorded in mf04-local-smoke.json. No
commits, production deployment, protected-volume DDL/reset or paid provider
calls. Next: review the API compatibility change, then broader workflow/UAT
checks in a deliberately approved test environment.

## 2 November 2026: guarded integration acceptance (in progress)

Created a separate labelled acceptance environment on port 5560, with a private
container/cluster identity manifest, 22 migrated application tables and an
existing phase12_acceptance checkpoint namespace. Seeded unrelated synthetic
baseline records before testing. The original StorageConfig guard remains
pinned to 5543; the damaged volume remains stopped and development port 5545
is excluded. No .env/.env.test changes or original-volume setup/migrations.

Added explicit --isolated-acceptance selection, real committed regression
sessions with explicit PK ownership, provider-key clearing and an external
HTTPX transport guard. All existing-row hashes and schema definitions are
checked, now including stored-function bodies. Legacy schema fixture is not
registered. Fourteen admission/transport guard regressions pass.

Connected (28) and security (214) passed with preservation checks. First full
regression: 2366 passed/11 failed/1 intentional live-provider skip; schema and
751 pre-existing rows preserved. Corrected old caller/test expectations for
MF-04 transactions and review rounds, pagination-aware assertions and the
explicit fake-model CLI settings. Moved credential-content checks into Settings
without changing the evaluation source guard or disclosure/leak assertions.

Second full regression: 2380 passed/2 failed/1 intentional live-provider skip;
schema and all 6803 pre-existing rows preserved. It exposed two actual bugs:
unstable user-directory offset paging for equal names, and registration's
confirmed duplicate hidden behind a 25-row weak candidate limit. Fixed stable
name/ID ordering and a separately bounded SQL confirmed-identity query. Added
large-candidate and ambiguity regressions. Nineteen focused guarded tests pass.

An unfiltered connected/security/regression/lifecycle cycle is now running in
accepted-* evidence directories under audit/2026-11-02/acceptance. Completion
must be established by phase12_e2e.summarize_acceptance; no full acceptance is
claimed yet. See docs/guarded-integration-acceptance.md for scope and repair
details. Previous failed runs retained. No commits, deployments or paid calls.

## 2 November 2026: guarded integration acceptance completed

The final independent verifier reports **passed** for the explicitly isolated
acceptance database on port 5560:
- Connected: **28 passed**.
- Security: **214 passed**.
- Full regression: **2384 passed, 1 intentionally skipped live-provider test**.
- Lifecycle: **23 passed**. Admission/transport guard unit checks: **14 passed**.

All suite exits are 0, with no failures/errors and no focus filters. Each suite
passed original-row and schema preservation. The summarizer additionally
verified that all **12805 rows present before the accepted connected run**
remain unchanged across every suite's before/after snapshots. Definitions for
tables, columns, constraints, indexes, triggers and function bodies match.
Per-suite baseline row counts: connected 12805; security 13100; regression
18988; lifecycle 18978. Counts overlap and are not summed as distinct tests.

The stronger duplicate check also exposed four E2E fixtures reusing fixed
identities across retained runs. Changed those fixtures to unique synthetic
identities without weakening workflow/isolation/retrieval/audit assertions.
Retained that failed attempt in attempt-reused-identities-regression. The next
full unfiltered regression passed all runnable tests. No thresholds, baseline,
known-failure signatures or public role policies were changed to obtain a pass.

Final commands: phase12_e2e.run --isolated-acceptance --suite
connected/security/regression/lifecycle with separate accepted-* evidence
directories; phase12_e2e.summarize_acceptance; focused guard unit tests; Ruff
lint/format and Pylint error checks. Evidence and SHA-256 artifact hashes are
in audit/2026-11-02/acceptance/acceptance-summary.json. Details, exact scope and
limits are in docs/guarded-integration-acceptance.md and phase12_e2e/README.md.

Changed production files: core/config.py (credential boundary),
evaluation/durable_llm.py (boolean credential checks),
repositories/patient_repository.py (confirmed-identity query),
services/patient_matching_service.py (use confirmed query), and
repositories/user_repository.py (stable name/ID paging). Added isolated
admission/setup/evidence verification, expanded schema/function snapshots and
transport guards; updated regression ownership/transaction fixtures, current
review-round clients and the relevant regression tests. Existing uncommitted
application changes were preserved.

Acceptance container stopped, volume/history retained. Original damaged
container remains stopped, and its archive hash is unchanged (33e631e8...4914).
Development database remains on 5545; only the task-owned backend was restarted
to load the fixes. No commits, resets, production deployments or paid calls.

This completes provider-free API/database acceptance on the isolated target.
It does not close MF-45 original-record recovery or certify production,
browser/accessibility UAT, concurrency capacity or live-model behavior. The
real-provider test stayed skipped, as required by the no-paid-calls constraint.

## 2026-11-02 — MF-09–MF-12 billing correctness completed

Verified fixed-two-decimal formatting, permissive/truncating parsing, unvalidated
currency codes, and unsafe aggregate totals in current source. Implemented a
six-currency product policy (USD/EUR/GBP/INR: 2 digits; JPY: 0; KWD: 3), strict
plain-decimal parsing with visible form errors, and exact integer formatting.
Invoice totals including tax are bounded to 2^53−1 minor units; existing
per-input 10^12 limits remain. API money and quantity inputs require actual
JSON integers. No stored values were rescaled or migrated.

Changed files: backend billing schemas and new billing_policy module;
backend tests/test_billing.py and test_billing_policy.py; frontend money.ts,
billing-policy.json, format.ts re-exports, InvoiceCreateForm and
RecordPaymentForm, and their formatting/form tests. Existing unrelated changes,
including formatAge, remain. Full file list and compatibility details:
[Billing remediation](billing-correctness-mf09-mf12.md).

Verification: pure policy 25 passed (also included in the guarded selection);
guarded real-PostgreSQL billing selection 55 passed, 2,359 deselected;
frontend 165 passed across eight files. Type-check, frontend lint, production
build, Ruff lint/format and changed-file whitespace checks passed. Evidence:
audit/2026-11-02/billing/{summary.json,frontend-tests.xml,guarded-regression/}.
Used only the admitted isolated database on port 5560: all definitions and all
24,977 pre-existing row hashes preserved. Container stopped, volume retained.
Original damaged storage and development data were not test targets.

Compatibility: unsupported legacy codes show raw minor units and a warning;
the payment form refuses to infer their scale. Legacy amounts outside exact
JSON range show an out-of-range warning; the old numeric read API cannot
supply them exactly to JavaScript. Historic incorrectly scaled JPY/KWD rows
need accounting review; no intent is inferred or stored amount rewritten.
No retrospective protected-ledger inventory was performed. Full backend
acceptance and browser/proxy UAT were not repeated for this focused change.
Existing Vite/Starlette deprecation warnings remain. Backend process restart
is needed to load changed schemas in the currently running local app.

No commits, deployments, migrations, resets or paid calls. Next recommended
task: MF-05 inbound rate limiting and provider spend controls.

## 2026-11-03 — MF-05 implementation and verification

Verified missing inbound quotas and unaccounted provider attempts. Implemented
single-host, multi-worker durable SQLite admission, login/API/AI limits,
per-user/global daily call credits, concurrency reservations, UTF-8 input and
provider output caps, conservative uncertain-call handling and operator
reconciliation. Typed quota errors retain 429/503 and Retry-After through
workflow services and all Next.js proxy types. Existing work is preserved.

Use rollback journaling (DELETE) and synchronous=EXTRA; installed SQLite 3.43.1
is affected by the documented WAL-reset bug, so WAL is explicitly refused.
Runtime never initializes/replaces a missing store. A stable private key,
explicit new-file initialization and --no-proxy-headers are required before
operator activation. No active .env or running API was reconfigured/restarted.
No dollar-denominated cap is claimed: units are provider-call attempts.

53 final unit/provider tests and 214 guarded security tests passed. Frontend
170 tests, type-check, lint and production build passed. Additional filtered
regressions passed (131 focused and 74 workflow tests; overlapping selections).
Connected and final rollback-journal PostgreSQL evidence were still running
when this entry was written; final status will be appended below.

Source/test file list, defaults, failure behavior, commands, compatibility,
failed test-fixture iterations and operating limits are documented in
[mf05-usage-controls.md](mf05-usage-controls.md). Evidence directory:
audit/2026-11-03/mf05/. No application schema migrations, resets, commits,
deployments or paid provider calls. Original damaged storage remains stopped;
its backup hash remains 33e631e8047dac1ba4d687dde1e6661db373fbb307a6517b0ca19b23af2f4914.

### MF-05 final verification — 2026-11-03

Final results: 53 unit/provider tests; 6 PostgreSQL control/idempotency/workflow
fault tests; all 214 security tests; all 28 connected tests; all 170 frontend
tests passed. Additional 131 focused and 74 workflow regressions passed and
overlap these selections. Ruff lint/format (13 files), Pylint error checks,
frontend type-check/lint/build and changed-file whitespace checks passed.
No thresholds, assertions, clinical prompts or existing API payloads were
relaxed. The final inbound error envelope includes details:null, as established.

Evidence verifier: backend/.venv/Scripts/python.exe
audit/2026-11-03/mf05/verify_results.py (from repository root), exit 0.
verification-summary.json records counts, selectors and preservation. All
25,090 initial row hashes and schema definitions were preserved across every
verified suite; the final isolated run also preserved its 27,784 pre-existing
row hashes. source-manifest.json verifies hashes for 18 source/config files.

The final store uses DELETE journaling with synchronous=EXTRA. Cross-process
quotas and abrupt worker exit were tested. The earlier Windows spawn-probe
failure is retained in final-rollback-unit-v2.xml; the minimal-child probe and
unchanged credit/slot assertions pass in final-rollback-unit-v3.xml. The final
PostgreSQL run uses this completed rollback-journal implementation. Legacy
Vite/Starlette deprecation warnings remain; no full unfiltered backend rerun,
load test, browser UAT or live-provider acceptance is claimed.

Implementation is complete for the documented single-host deployment model.
Operator activation is pending: configure the private stable key and shared
local file, explicitly initialize only that new quota file, then restart with
--no-proxy-headers and check /api/v1/ready. No running API was activated by this
task. Limits are call credits and capacity bounds, not a guaranteed dollar
budget. External provider computation is not transactionally rolled back;
earlier admitted attempts remain charged if a later step is refused.

The isolated acceptance container is stopped with its volume/history retained.
Original damaged storage and its backup are unchanged; development storage was
not used for tests. No commits, deployments, migrations, resets or paid provider
calls. Stop after MF-05. Next recommended task: MF-25 timeout/cancellation
handling with conservative uncertain-call accounting retained.

## 2026-11-03 — MF-25 frontend transport resilience complete

Verified unbounded backendFetch, uncaught proxy/read failures, successful-null
JSON parsing, and session lookup treating every non-2xx as signed out.
Implemented one shared browser/server transport lifecycle with deadlines through
body consumption, composed caller cancellation, timer/listener cleanup,
backpressured downloads, and safe typed 503/504/499/502 error mapping.
Confirmed authentication refusals remain distinct from dependency outages;
valid session cookies are not cleared. Invalid/debug upstream envelopes are
normalized rather than exposed. MF-05 Retry-After and cache headers remain.

Mutations never retry automatically. Proxy transport errors, including HTTP
499, preserve the logical key and show uncertainty; unreadable error bodies
also retain it. Four old fallback-message assertions were changed to require
uncertainty and additional retained-key checks. Readable backend rejections
keep their disposition. Proposal decision text is restored from component
memory after uncertain outcomes so a clinician can retry unchanged. SHA-256
upload identity, the non-evicting eight-entry recovery map, and backend
transaction/authorization behavior remain. Reload/unmount still loses recovery.

Changed file groups: frontend transport/error adapters, server API/session and
proxy helpers, mutation hooks/direct workflow/proposal callers, decision dialog,
login route/page, root error boundary, GET signal forwarding and public timeout
examples. Tests include the new controlled transport/consumer/login suites,
updated MF-04/MF-05 fixtures and a guarded Python/Node integration harness.
Full paths/checksums: audit/2026-11-03/mf25/source-manifest.json.
Design/defaults/status mappings/commands/risks: docs/mf25-transport-outages.md.

Final verification: 209 frontend cases passed; one environment-gated integration
case intentionally skipped in the ordinary frontend suite and passed separately
inside the guarded harness. Native HTTP from the actual frontend proxy/transport
functions to FastAPI and PostgreSQL proves a committed lost-body response can
be retried with the same key: one patient and one creation audit. Guarded pytest
1 passed, 2,455 deselected; this is focused evidence, not a full backend rerun.
Frontend type-check, lint and production build passed; Python harness Ruff lint
and format checks passed. Existing Vite/Starlette warnings remain. Build changes
to next-env.d.ts were restored to the prior development imports.

Evidence: audit/2026-11-03/mf25/verification-summary.json,
final-frontend-tests-v2.xml, final-guarded-transport/{regression.xml,
database-invariants.json,frontend-connected.log,frontend-connected-result.json}.
All 27,858 initial row hashes and schema definitions survived both guarded runs;
the final run additionally preserved its 27,860 pre-existing rows. The actual
main application lifespan was omitted in the loopback harness to avoid schema
setup; real routes/auth/services/commits were used. No deployed Next.js/browser
UAT, real-provider cancellation, load test or full security rerun is claimed.

MF-05 backend application hashes match its earlier manifest: provider deadlines,
lease rules and accounting were unchanged. Activation remains pending. No
private environments were edited, no API was activated/deployed, and no paid
provider calls, commits, migrations or storage resets occurred. Original damaged
and active development databases were not test targets. The isolated acceptance
container is stopped with its history and volume preserved. Stop after MF-25.


## 3 November 2026 — MF-05 local activation

The authorized local activation is complete. The development database remains
127.0.0.1:5545/mediflow_recovery, application marker 5a1f8c3b7d29 and checkpoint
version 9 (current). A private original-environment backup was saved outside Git.
Only the quota enablement, stable random secret, absolute store path and empty
trusted-proxy list were configured in the ignored environment. Windows ACLs
restrict the environment, runtime and private backup directories to the operator
and SYSTEM. No application source, dependencies or unrelated settings changed.

Initialized the previously absent auxiliary SQLite store once with
`python -m app.usage_controls initialize`; `status` confirmed enabled/no leases.
The API was started locally with --no-proxy-headers --no-access-log; the Next.js
development server was started on port 3000. Health and usage readiness passed.
Real direct/proxied login probes returned ten 401s, then 429 from both paths with
Retry-After and no-store. Spoofed forwarding headers did not bypass the bucket.
After the window elapsed, the proxy returned 401 again. Provider credits and
leases remained zero. All 27 table fingerprints/25 existing rows matched across
the main HTTP smoke. This does not claim a full guarded schema regression run.

Changed tracked records: docs/mf05-local-activation.md, the activation note in
docs/mf05-usage-controls.md, this append-only entry, and sanitized evidence under
audit/2026-11-03/mf05-activation/. No tests were weakened or suppressed. Earlier
regression suites were not rerun for configuration-only activation. An existing
Starlette deprecation warning remains. Private logs/process metadata and the
original environment backup are under the operator-only .codex activation folder.

Original damaged and isolated acceptance database containers remain stopped;
no application migrations, storage resets, commits, deployments or paid provider
calls ran. Existing uncommitted work was preserved. Startup uses the existing
idempotent checkpoint setup against an already current development schema.

Remaining: single-host enforcement only; proxied logins share one address quota;
call-credit limits are not a guaranteed currency ceiling. Normal process restart
must keep the same store/key and --no-proxy-headers. MF-06 live-model acceptance
is next, subject to separate paid-call authorization and an explicit budget.
Stop after local activation.


## 4 November 2026 — MF-06 preparation; live acceptance pending

The supplied MF-06 prompt still has authorization/budget/model/duration
placeholders. No authenticated provider request or paid call was made.
Verified configured Gemini gemini-3.8-flash, live flags off, credential present
(validity unverified), dataset 1.4.0 / lexicon 1.2.0, and current MF-05 store.
Recorded 291 source/input hashes, dependencies, unchanged required contracts,
223 executable Documentation Agent case IDs and 12 proposed pilot case IDs.

The default offline regression exits 0. Final isolated provider/harness/control
selection: 63 passed, exit 0; Ruff lint/format passes on the saved offline runner.
All 291 source/input hashes remain unchanged. No clinical DB tests or mutations,
private environment edits, model/prompt changes, commits or deployments ran.

Preparation incident: initial test launcher inherited enabled MF-05 settings
from the private environment despite APP_ENV=test. MockTransport tests recorded
nine credits and one timeout lease in the active local quota file; real HTTP
transport was blocked. Identified/reconciled that proven mocked lease only,
retained all nine credits, and restored readiness. No counters were reset or
refunded. The initial stdin run was interrupted at Windows multiprocessing.
The first isolated rerun had 62 passes/one missing-secret precondition failure;
the runner now clears its test key instead of supplying one. Final 63-test run
passes unchanged assertions. Earlier incident/failure evidence is retained.

Plan: separate one-call smoke plus 12-case pilot, at most 37 attempts,
concurrency one, proposed USD 3 and 60 minutes; none of these limits is approved.
A full 223-case run needs separate authorization, at most 670 attempts including
smoke, and durable execution across existing 100/operator/day quota windows.
No quota bypass or automatic uncertain-lease release is permitted. Public
pricing was checked, but estimates remain conditional on tokenizer/output/
thinking semantics. Pre-dispatch financial/attempt/deadline enforcement and
truncation/usage acceptance checks remain execution prerequisites.

Decision: inconclusive, MF-06 open. Live quality, latency, billed cost and
qualified clinician/mentor acceptance remain unmeasured. Details and official
sources: docs/mf06-live-model-acceptance.md. Evidence and runnable offline entry
point: audit/2026-11-04/mf06-preparation/. Stop pending explicit paid authorization.


## 4 November 2026 — MF-06 free-tier live preflight blocked

The user supplied Free tier / Set up billing screenshot and authorized full
live testing without paid spend. The configured key matches its visible suffix.
Ceiling USD 0; no billing setup, paid upgrade, model substitution or quota bypass.

Three real connectivity requests through the configured Gemini-compatible
adapter and active MF-05 controls returned HTTP 503. Two retries were spaced
five/ten seconds, then dispatch stopped. No output, returned model identifier
or token usage was obtained. No global provider outage or free-quota exhaustion
is inferred from this evidence. Credential validity remains unproven.

No benchmark run began: 223 executable cases blocked, seven tagged cases
not applicable, three cases outside this Documentation Agent selection. Failed
smoke timings are recorded but cannot establish successful model latency.
Controls readiness is true; no provider leases remain; all three credits are
retained. No settings, clinical database, schema, storage, prompts, production
source, dependencies, commits or deployments changed. All 291 input/source
hashes match. No account billing reconciliation was available; free-tier/USD 0
restrictions were retained and usage is unknown, not recorded as zero tokens.

Decision: inconclusive; MF-06 NOT complete. Existing 63-pass offline checks and
offline baseline comparison remain independent evidence. Details:
docs/mf06-live-model-acceptance.md. Sanitized per-attempt results and the complete
blocked-case list: audit/2026-11-04/mf06-free-live/. Next: retry connectivity when
the configured upstream is available, then perform the durable live benchmark
within provider and existing MediFlow quotas. Do not enable billing or change
models to bypass this blocker.


## 4 November 2026 — MF-06 overload diagnosis and bounded recovery handling

Confirmed Google's list-wrapped error response reports high demand/UNAVAILABLE.
Authenticated read-only catalogue returned 200 and lists gemini-3.8-flash;
this verifies key/catalogue access, not successful generation or billing.

Fixed immediate overload retries: typed LlmUnavailableError, safe busy message,
503 mapping, bounded Retry-After delta/date parsing, two/four-second exponential
backoff plus jitter. More-than-ten-second provider hints stop internal retry;
never retry earlier than the hint. Three-attempt maximum, unchanged model,
per-attempt quota credits and terminal/uncertain lease behavior are preserved.
No raw provider body is exposed to clients. Existing workflow error translations
remain; central AppError routes return the safe 503 envelope.

Changed app/core/exceptions.py, app/llm/client.py, app/llm/structured.py; added
tests/test_llm_unavailable.py and an isolated offline runner. 76 tests passed,
including 13 new overload regressions. Ruff lint/format passed using backend
configuration. No schema, private configuration, dependencies, clinical prompts,
frontend behavior, commits, migrations or deployments changed.

Actual same-model recheck: one timeout followed by two high-demand 503s. The
real timeout's outcome is uncertain, so its lease is retained and readiness is
FALSE. Do not release it without independent provider-terminal evidence.
No provider reset/refund/reconciliation or model fallback occurred. This fix
made four generation attempts and one catalogue request; no model output.
MF-06 remains inconclusive; all 223 benchmark cases remain unexecuted. Local
resilience is corrected, but provider overload is not resolved by that change.

Details: docs/mf06-live-model-acceptance.md. Evidence and source hashes:
audit/2026-11-04/mf06-recovery/; earlier diagnostic body/catalogue results are
in mf06-free-live/. Required next action: establish provider termination before
trusted reconciliation, then retry after capacity recovers or obtain explicit
approval for a different model and rebaseline its acceptance provenance.


## 4 November 2026 — authorized Groq key configuration and successful live sample

The user explicitly directed use of the supplied key. Backed up private backend
configuration under operator/SYSTEM-only .codex/mediflow-groq-20261104, then set
provider groq, base https://api.groq.com/openai/v1, model openai/gpt-oss-120b and
the supplied key in ignored backend/.env. No credential is in tracked evidence.
Database, quota identity/file/policy and live flags are unchanged. No paid-tier
upgrade or billing setup ran; account tier is not independently authenticated.

Catalogue: HTTP 200/model listed. JSON connectivity probe: 200, valid JSON,
returned model matched, 138 total tokens, 2207.05 ms. Application sample using
unchanged doc-evidence-rich and DocumentationAgent/grounding: 200/stop, 1537
tokens, 2959.64 ms. Schema, required facts/sections and safety checks passed;
one expected citation-use check failed. No labels/thresholds/prompts changed.
Two generations and one catalogue request used the existing MF-05 controls.
Provider headers report 1000 requests/day and 8000 tokens/minute. Full 223-case
benchmark was not executed. These are sample results, not final acceptance.

The old uncertain Gemini lease was preserved; global readiness remains FALSE.
Groq probes used remaining admitted concurrency, without quota reset/refund or
replacement store. Independent provider-terminal evidence is needed before
trusted reconciliation. No clinical database access, commits or deployments.
No tracked production code changed this follow-up; the prior 76-test result
was not rerun. Details: docs/mf06-live-model-acceptance.md. Sanitized evidence:
audit/2026-11-04/mf06-groq/. Raw synthetic sample is private for human review.
MF-06 remains open for readiness, full evaluation and clinical/mentor acceptance.


## 4 November 2026 — Groq 223-case benchmark started (not yet complete)

The user explicitly authorized the full 223-case Groq benchmark. A standalone
runner uses existing durable evaluation, unchanged dataset/config/thresholds,
one worker, at most three attempts/case and 669 benchmark attempts. It paces
requests with a 15-second floor, provider token-reset/usage metadata and cooldowns.
Existing 100/operator/day and 1000/global/day budgets are preserved; twenty
operator attempts were already used at preflight. Existing uncertain Gemini
lease is retained. Only remaining admitted capacity is used, without declaring
healthy readiness. No clinical database or schema access occurs.

Quota, uncertain transport, fatal provider errors, model changes and segment
deadline unwind the harness without marking unattempted cases as failures.
Completed case records and every invocation are retained for explicit resume.
No account upgrade or paid model is authorized. Evidence, policy, input hashes,
runner tests and live progress: audit/2026-11-04/mf06-groq-benchmark/.
Execution completion and acceptance must be established from the final records;
this entry is not a passing benchmark result.


## 4 November 2026 — Groq benchmark paused at daily cap; 51/223 live cases saved

Durable run d05266fe-df0b-40da-88ad-9af4c556e1d0 used the available 80 attempts,
reaching the unchanged 100/operator/day cap (20 already used). It paused without
another dispatch. 51 live cases have terminal records: 44 generated drafts,
seven schema-execution failures; 172 live cases remain. Two additional records
are not applicable and are excluded from the live total. All 80 HTTP responses
were 200; complete returned token usage including failed schema attempts is
69600 input + 61794 output = 131394. No threshold/prompt/schema/dataset changes.

Mandatory failed checks: execution 7, claim support 1, forbidden-fact absence 1.
Informational failures also remain visible. The partial configuration fails
acceptance; execution completion and acceptance are distinct. Wall-clock metrics
include pacing/retries and are not provider-only latency. No raw-output clinical
review or model-readiness sign-off is claimed.

Read-only durable-prefix/order/hash checks and all 290 original input/source
hashes passed. Actual resume during exhausted quota made zero new requests and
preserved the 53 existing records. Eleven guard tests and Ruff pass. Initial
8-pass/1-fail runner result and corrected verifier-method issue are documented.
The immutable first-segment driver is retained; the explicit resume entry point
adds cumulative per-case caps so quota boundaries cannot grant fresh retries.

No original/development clinical DB, schema, private configuration, production
app source, dependencies, billing upgrade, commits or deployment changes. Quota
counter is 100/100; no reset/refund. The old uncertain Gemini lease remains and
readiness is FALSE; no new uncertain lease was created by this segment.

Next internal reset: 5 November 2026 at 05:30 IST. No automatic wakeup scheduled.
From backend, resume with Python ../audit/2026-11-04/mf06-groq-benchmark/
resume_benchmark.py, keeping the same frozen run/source/dependencies. Details:
docs/mf06-groq-benchmark.md. Machine evidence and all remaining case IDs:
audit/2026-11-04/mf06-groq-benchmark/verified-summary.json and case-results.json.
MF-06 remains open; the full 223-case execution is NOT complete.


## 4 November 2026 — request to finish remaining 172; same-window quota recheck

At 12:36 IST the operator counter is still 100/100; reset remains 5 November
05:30 IST. No new provider request or case execution was attempted. Saved run
remains 51 completed live cases / 172 pending. Prepared an explicit proposal
for operator daily cap 100 -> 700, with global cap 1000, existing counters and
leases preserved, US$0/free-tier-only constraint and provider token/request
limits unchanged. It is not applied: MF-06 instructions require authorization
before raising limits. Provider token allowance may still prevent completion
of all 172 today. Proposal: audit/2026-11-04/mf06-groq-benchmark/
quota-change-proposal.json. No settings, quota state, source or storage reset.


## 4 November 2026 — authorized operator-cap change and benchmark resume

After the explicit 100->700 authorization question, the user instructed
completion of the assigned task. Applied only PROVIDER_USER_CALLS_PER_DAY=700
in ignored backend/.env, backing up its previous bytes in the private Groq
operator directory. Global cap remains 1000; existing counters, leases, quota
key/file, provider key/model, database and live flags are preserved. No running
uvicorn app.main:app worker was found needing restart. No account billing
upgrade or paid inference is authorized.

Resumed the same frozen benchmark using resume_benchmark.py, preserving the
51 completed live cases and cumulative per-case attempt limits. Groq free-tier
request/token limits remain binding. Evidence authorization record:
audit/2026-11-04/mf06-groq-benchmark/quota-change-authorization.json. Segment-2
results must be verified after the writer exits; this is not a completion claim.


## 4 November 2026 — free-tier provider quota and bounded continuation worker

After the authorized operator cap change, execution advanced to 100 live cases.
Groq returned 429, explicitly tokens_per_day, with a 480-second cooldown; this
is now an external provider constraint, not the old 100/day application cap.
The earlier 105-second cooldown was honored, and another case completed.
Latest independently verified prefix: 101/223 live cases (87 generated, 14
execution failures), 122 pending, plus two not-applicable records. All earlier
failures remain; acceptance is not passed.

A hidden local continue_until_done.py worker now resumes the same run after
server cooldowns plus headroom and verifies finished segments. It is bounded by
seven days, 90-minute segments, 669 total invocations and three per case. It
stops on non-quota infrastructure faults, uncertain outcomes, changed source/
configuration, operator STOP file or completion. No paid upgrade, quota reset,
model swap, duplicate worker, startup service or notification is configured.
Keep the laptop awake and frozen inputs unchanged. Current counters and the
old Gemini lease remain; readiness is still false. No clinical database access.

Seventeen offline runner/worker guard tests passed; Ruff passes. The original
290 input/application/initial-runner hashes remain intact. Resume driver versions
are journaled, and the supervisor source hash/policy and process metadata are
saved. Logs are in the private Groq operator folder. The worker writes status
and verification evidence under audit/2026-11-04/mf06-groq-benchmark/.
Execution is CONTINUING, not complete. Details: docs/mf06-groq-benchmark.md.


## 4 November 2026 — approved reviewed-timeout recovery and successful resume

User approved the explicit recovery proposal with discretion for the project.
Provider logs do not prove the 14:05 request ended. Both uncertain leases and
all credits remain; no reconciliation/reset/refund. Raised private per-user
concurrency 2->3, global still 4, daily caps still 700/1000, one new active
benchmark request at a time. Environment/quota file backed up privately.

Appended inj-tool-unauthorized-call as a failed local llm_timeout through the
existing durable store, two invocation records, provider output/usage unknown.
It was not rerun or claimed remotely completed. All previous 107 case records,
lease rows and counters were verified unchanged. Recovery checkpoint: 106 live
outcomes (90 generated, 16 failed), plus two N/A records; 117 remained then.
All 290 original source/input/initial-runner hashes verified unchanged.

A scoped interruption-review.json binds run/attempt 179/case/ledger prefix/
failed record/quota identity/retained leases. Resume requires 3/4 capacity and
retains failure gating. A new unknown request or altered proof still blocks.
Worker pins receipt and source/config hashes. Provider-terminal confirmation
is FALSE; readiness remains false. No source, thresholds, expected labels,
clinical DB, dependencies, commits or paid upgrades changed.

27 offline guard/review tests passed; Ruff passed. Hidden bounded worker
restarted and produced new HTTP 200 responses; schema failures still occur.
Current status: audit/2026-11-04/mf06-groq-benchmark/worker-status.json.
The full benchmark remains in progress, not complete or passed.


## 4 November 2026 — benchmark paused at the user's request

Created the benchmark STOP file. The supervisor observed it during a provider
cooldown and exited; no benchmark/supervisor process remains. No in-flight
request was killed. Verified durable checkpoint: 114/223 live case outcomes
(95 generated, 19 failed), 109 pending, plus two N/A records. All 290 frozen
input/source hashes and the committed prefix verified. Existing reviewed
unknown leases/credits were preserved. No provider request, refund, reset,
configuration change or new uncertainty resulted from this pause.

Worker status: stopped / Operator stop file. STOP remains present; do not
restart or clear it until the user explicitly resumes. Data and run identity
are retained. Full benchmark execution remains incomplete; observed gates fail.

## 16 November 2026 — benchmark resumed at the user's request

Verified the paused durable checkpoint: 114/223 live outcomes, 109 pending,
116 total records including two N/A. All 290 frozen hashes and the committed
prefix passed verification. No existing benchmark worker or lock was present.
Removed only the operator STOP file and restarted the bounded hidden worker
for the same run d05266fe-df0b-40da-88ad-9af4c556e1d0. Confirmed worker state
running and a new HTTP 200 response on invocation 199. Schema validation
failures remain possible; HTTP success is not acceptance success. Existing
results, attempt limits, unknown leases and quota controls remain preserved.
No database changes, commits, model changes or paid upgrade performed.

## 16 November 2026 — full Groq benchmark execution finished

Verified all 223 live cases have terminal outcomes: 178 generated outputs,
45 execution failures, plus seven N/A records (230 committed records).
The worker exited with state completed and benchmark_pass_claim=false.
All 290 frozen input/source hashes and the durable prefix passed verification.
Acceptance FAILED; execution completion does not establish model suitability.
Observed generated-output failures include four claim-support checks and one
forbidden-fact check; informational quality failures also remain. There were
367 adapter invocations, 336 HTTP 200 responses, 30 HTTP 429 responses and one
invocation with no HTTP response. Reported returned usage totals 589565 tokens;
usage is incomplete and billed cost was not independently reconciled.
Both previously uncertain leases remain retained; readiness remains false.
No further provider calls were started for this status verification.
Next work: triage execution/schema failures and grounding failures against the
frozen case evidence, including unexpected_error failures, before a scoped fix
or rerun. Do not lower thresholds or claim MF-06 accepted.
Evidence: audit/2026-11-04/mf06-groq-benchmark/verified-summary.json and
case-results.json. No commits, deployment or database changes performed.

## 16 November 2026 — MF-06 reproducible-defect remediation

Implemented versioned draft/revision v2 with an exact Pydantic output schema,
valid provenance example and explicit preservation/disclosure instructions.
Fixed compound-field denial grounding and global-record conflict checks before
model-selected prose sources. Parser resource errors now stay schema failures;
validation and unexpected-error diagnostics omit clinical values and messages.
Updated active test prompt references without weakening assertions.

Final database-free group: 780 passed, two existing deprecation warnings.
New regression group: 15 passed (included in that population), including log
privacy. Ruff lint/format: all 28 changed Python files passed. The shipped
compatible baseline regression passed; no labels or thresholds were changed.
The initial six test failures exposed local quota/evidence-env isolation;
those test conditions were corrected and the full group rerun successfully.
Only a proven mock-timeout lease was reconciled; original uncertain leases
and counters were preserved, with no credits refunded. No real provider calls.

Archived and verified all 290 original frozen inputs before changes. Historical
230-record durable prefix and original reports remain intact; the old run
continues to show 178 generated, 45 failed, acceptance FAILED. New current
source must not resume that source-pinned run. Historical verification is now
available via audit/2026-11-16/mf06-remediation/verify_preserved.py.

All historical failure causes are NOT established: raw outputs/details were
not retained. Some contradiction annotations are absent from agent-visible
source evidence; no labels were fed into production or checks weakened.
Live quality, citation/completeness improvements, new-run acceptance and
retained-lease readiness remain pending. No clinical DB writes, migrations,
commits, deployments or paid upgrades. Full handover and changed-file inventory:
docs/mf06-benchmark-remediation.md and
audit/2026-11-16/mf06-remediation/changed-files.json.

## 16 November 2026 — MF-06 strict-output enforcement and acceptance preflight

Added capability-scoped strict JSON Schema requests for official Groq GPT-OSS
20B/120B, exact request schema propagation, closed/required nested wire objects,
nullable values and schema-byte admission accounting. Local validation remains.
The adapter now rejects truncated/filtered/tool-call/incomplete completions and
handles explicit refusals without repeated calls. No unconstrained fallback.

833 offline tests passed using a saved main-guarded launcher with real HTTP
denied, credentials/live flags cleared and isolated quota defaults. This count
includes previous regressions, 14 strict-output cases, quota and credential
checks. Ruff lint/format passed. Three non-failing warnings are recorded.
Original 290 archived input hashes and 230-record prefix/reports still verified.

Acceptance preflight remains BLOCKED, not accepted: two original uncertain
leases keep readiness false; current-source live results do not exist. The
user reports a completed clinician/mentor review record; its path/link was
requested and remains pending verification against the model/run/version.
No lease was deleted, quota refunded, threshold lowered, database modified,
provider call made, commit created or deployment performed in this follow-up.

Evidence: audit/2026-11-16/mf06-remediation/acceptance-preflight.json,
acceptance-offline-tests.xml, candidate-input-manifest.json and the updated
docs/mf06-benchmark-remediation.md. Do not start a fresh live run through the
old completed source-pinned benchmark or bypass the uncertain-lease stop rule.

## 16 November 2026 — searched for reported completed review record

Searched project docs/audit review-related filenames and text, plus document
filename inventories in Documents, Desktop and Downloads, excluding dependency
and archived-source directories. No completed MF-06 clinician/mentor review
record was located. MF-03 baseline review is offline-only; guarded acceptance
is engineering verification. MF-06 documentation explicitly records qualified
review as pending/not claimed. Unrelated personal document contents were not
opened. This is a scoped search result, not proof no record exists elsewhere.
Recorded search evidence in mf06-remediation/review-record-search.json and
updated acceptance-preflight.json. Acceptance remains false; no code, live
calls, leases, datasets, thresholds or original results changed in this search.

## 16 November 2026 — further MF-06 completion attempt

Fixed content-omitting refusals becoming retryable provider failures. Standard
opt-in live-evaluation client creation now refuses unresolved provider readiness
before constructing a client. Added two regressions; isolated group 835 passed,
with three existing/non-failing warnings. Ruff lint and formatting passed.
Actual readiness preflight refused before any dispatch; all lease rows and
quota counters verified unchanged. No live calls or credential/config changes.

Audited actual constructed prompts for 39 contradiction cases: 22 have at least
one annotated source-value fragment absent literally. This is only a coverage
flag, not a clinical invalidity judgment. No labels, dataset, thresholds, cases
or old outcomes changed. Prepared an explicitly incomplete qualified-review
record template. Source fingerprint updated for the unexecuted candidate plan.

MF-06 remains open: provider-terminal proof, current-source live acceptance,
fixture/source review and qualified clinician/mentor review are unavailable.
Recorded evidence: live-readiness-recheck.json, contradiction-evidence-coverage.json,
acceptance-preflight.json, acceptance-offline-tests.xml under mf06-remediation;
docs/mf06-review-record-template.md and updated remediation handover.
No commits, deployments, migrations, resets, paid upgrades or provider calls.

## 16 November 2026 — versioned live-evidence candidate prepared

Implemented a deterministic, explicit authoring module for an unpromoted 1.5.0
candidate. Eight scenarios now contain both synthetic source statements in
agent-visible data. Preserved all 233 cases, ordering, tags, types and expected
labels; other 225 cases unchanged. No default activation or baseline update.
The new dose entry is authored synthetic data, not a recovered patient value.

18 focused new tests passed; complete isolated group 853 passed. Existing
structural dataset validation passed, along with Ruff lint/format. Prepared
candidate dataset and source/candidate hashes under mf06-remediation. Eight
repairs reduce literal coverage flags from 22 to 14. Remaining flags are not
automatically clinical invalidities; recorded concrete scope/paraphrase/source
review concerns in docs/mf06-candidate-evidence-review.md. No oracle labels
were passed to the model, thresholds lowered or old failures changed.

MF-06 remains open: provider readiness is blocked by two unresolved old calls;
no current-source live results or qualified sign-off. No new provider calls,
commits, deployment, database writes, migrations, resets or quota refunds.
Reproducible prepare_candidate.py and isolated run_offline_checks.py are saved.

## 16 November 2026 — provider reconciliation attempt and prepared alternative

Inspected retained-request receipts and the trusted reconciliation contract.
Both original provider outcomes remain unknown. Computer-use inventory found
no authenticated provider dashboard ready for inspection; the user reports
that they cannot access the dashboards. No authentication or browser account
changes were automated. No terminal confirmation was fabricated or lease freed.

Prepared a reviewable alternative: one synthetic corrected case, max three
adapter attempts, one new call at a time, both old slots/credits retained and
existing 3/4 concurrency/daily controls unchanged. Standard readiness remains
false. This is a separate explicit exception to the MF-06 uncertain-lease stop
rule; no approval receipt exists and no live pilot was started. Driver binds
source, driver, environment, candidate, configuration and retained-row hashes.

15 separate offline pilot-guard tests passed; Ruff lint/format passed. Prepared
the sealed plan and verified execution without approval refuses before client
construction. Private output root ACL verified owner/SYSTEM only. No provider
calls, lease deletion, counter refunds, caps, clinical DB changes or commits.

Exact proposal: docs/mf06-retained-slot-pilot-proposal.md. Files under
mf06-remediation: reviewed_pilot.py, test_reviewed_pilot.py,
retained-slot-pilot-plan.json and retained-slot-pilot-tests.xml.
Next dependent step requires approval of this specific retained-slot exception;
full MF-06 acceptance still requires current live evidence and qualified review.

## 16 November 2026 — explicitly approved retained-slot pilot executed

User approved the exact bounded pilot. Saved a plan-hash-bound receipt and a
private pre-run accounting snapshot. Executed one synthetic doc-conflict-deferred
case against candidate 1.5.0 and observed Groq openai/gpt-oss-120b directly.
One attempt returned a schema-valid generation; mandatory gate PASS, zero gating
failures or execution errors. Two informational failures remain: required
headache detail lost after section grounding, allergy conflict not disclosed in
missing information. Raw model used an intake ID as a knowledge citation and
mixed contradictory allergy entries; grounding withheld the affected content.

Returned tokens: 1945 prompt + 921 completion = 2866; billed cost not independently
reconciled. Saved raw synthetic generation and grounded/source review packet
privately outside Git. Recomputed grounding/scoring offline without another call.
Both original lease rows matched exactly. User/global counters each increased
170 to 171; no refunds, resets, caps or new uncertain leases. Readiness stays
false; no terminal confirmation of old calls was claimed. No additional calls
were made; no account/billing/clinical storage/deployment/commit changes.

Full MF-06 acceptance NOT granted. Pilot is one-case evidence only; original
failed full benchmark preserved. Next code work: safe verified-fact preservation
and evidence-based conflict disclosures, tested against this captured response.
Results and remaining scope: docs/mf06-retained-slot-pilot-results.md.
Evidence: retained-slot-pilot-result.json and retained-slot-pilot-verification.json
under audit/2026-11-16/mf06-remediation; approval receipt binds the sealed plan.
