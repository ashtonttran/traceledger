# Defects and limitations

Recorded 27 December 2026. No known failing Phase 1 implementation tests remain.
These limits stay visible rather than converting unavailable checks into passes.

| ID | Requirement / area | Status | Impact and follow-up |
|---|---|---|---|
| LIM-001 | REQ-O2C-002 | Open: environment validation pending | Docker is not installed here. Config/image/startup/bind-mount behavior cannot be certified locally. Run configured CI or README Compose smoke before marking Phase 1 gate passed. Native PostgreSQL/HTTP checks do not replace Docker verification. |
| LIM-002 | Test tooling | Open: low-impact dependency warning | Starlette TestClient uses an AnyIO BlockingPortal alias now deprecated by locked AnyIO. 52 tests pass; warning is unsuppressed. Revisit compatible dependency updates with actual test results; no product runtime failure observed. |
| LIM-003 | Scale / specification §11 | Planned Phase 6 | Real 10k smoke only, no million-row benchmark or accuracy/performance claim. COPY batches are implemented but full-size memory/runtime/index behavior remains unmeasured. |
| LIM-004 | Returns and credit linking | Intentional Phase 1 policy | All cancellation codes/negative quantities are separate quarantined exceptions. No historical matching invented. Add versioned eligible credit links with independently tested expected outputs in Phase 2. |
| LIM-005 | End-user UI/upload | Planned Phase 2/3 | Health API and developer data tasks only. Product dashboard and sandbox are not yet implemented. No claim of dashboard-only end-to-end usability in Phase 1. |
| LIM-006 | Trust boundary | Documented local scope | DB owner/filesystem owner can bypass triggers or rewrite artifacts/hashes. PUBLIC is caller-declared; trusted source fetching is official-URL-only and can pin expected hash. Roles, tenant separation, evaluator isolation and artifact authorization arrive with business/UAT surfaces. |
| LIM-007 | Local filesystem | Documented platform dependency | Atomic raw publication uses same-filesystem hard links. Standard NTFS/ext4 are suitable; unsupported network/virtual filesystems may reject it. Docker mount behavior remains part of LIM-001. |

Resolved during development: snapshot JSON parameters incorrectly called the optional
psycopg Jsonb.dumps override. Replaced with canonical JSON serialization; real database
ingestion, rollback, constraints and all integration cases now pass. No open failing
test is hidden by skips or expected-failure markers.
