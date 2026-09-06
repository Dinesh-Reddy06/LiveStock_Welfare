# Phase 2 Final Report — Professional Account Verification, Private Documents & Admin

Date: 2026-09-06
Scope: `SIH_2026_PHASE_2_VERIFICATION_ADMIN.txt`, items 0–11, built directly on top of the verified Phase 1 codebase and live Supabase project `xuzwmqmzeksmmhdvdawo`.

## 1. Item 0 — full account/data reset (executed and verified)

Before any Phase 2 feature work, every existing user account and every row of user-generated data was deleted from the live database, inside a single transaction so the operation was all-or-nothing:

- `DELETE` issued, in dependency order, against: `report_symptoms`, `report_media`, `alert_reports`, `case_updates`, `case_escalations`, `diagnostic_referrals`, `notifications`, `treatment_records`, `vaccination_records`, `alerts`, `health_reports`, `animals`, `herds`, `vet_service_areas`, `official_jurisdictions`, `profiles`, then `auth.users` — including the previous admin account, per the spec's explicit instruction that the new admin be created fresh afterward.
- Preserved untouched, as required: `locations` (12 rows), `facilities` (2 rows), `symptoms` (17 rows), `weather_observations` (7 rows) — reference/system data, not user-created.
- No schema, table, or migration was touched by the reset itself.
- One documented exception: `storage.objects` carries a `protect_delete()` trigger that rejects raw-SQL deletes ("Direct deletion from storage tables is not allowed. Use the Storage API instead."). None of the tools available in this session can call the Storage API, so 2 pre-existing objects in the `report-media` bucket could not be removed. This is disclosed, not hidden — a project owner with dashboard/API access should delete those 2 objects manually. No other cleanup was skipped.
- Verified post-reset and again just now, immediately before writing this report: `auth.users` = 1 row (the freshly-provisioned admin, see §6), `public.profiles` = 1 row (that same admin), and every other user-data table above = 0 rows. No demo/seed accounts exist.

## 2. Items 1–2 — registration model and professional details

- `VALID_ROLES` for self-service signup remains `FARMER, VETERINARIAN, PARA_VET, OFFICIAL` — `ADMIN` is not a member of this tuple, so it is rejected by Pydantic validation even if a crafted request tries to send it directly, not merely hidden from the signup UI.
- Farmers get an immediately-active profile (`verification_status = ACTIVE`) exactly as before.
- Vet/Para-Vet/Official signups now require, in addition to Phase 1's registration/location/service-area/jurisdiction fields, a `professional_id_number` (the vet's veterinary-council registration/license number, the para-vet's employee/registration number, or the official's employee ID) — validated required for these three roles and rejected for `FARMER`, mirroring the existing pattern for `primary_district`/`department`/`designation`.
- Their profile is created with `verification_status = PENDING` and does not become usable until an admin approves it.

## 3. Item 3 — private verification documents

- New `public.verification_documents` table: `id`, `profile_id` (FK → `profiles`), `document_type` (`GOVERNMENT_ID` / `LICENSE_OR_REGISTRATION` / `APPOINTMENT_OR_EMPLOYMENT_PROOF` / `OTHER`), `storage_path`, `original_filename`, `content_type`, `uploaded_at`. No file bytes are ever stored in this table — only metadata and a private storage path, per the spec.
- New Supabase Storage bucket `verification-documents`, created as **private** (`public = false`, verified live just now).
- Documents are written and read exclusively through the backend service role: `POST/GET /profiles/me/documents` (the caller's own application only) and, for admins, `GET/POST /admin/applications/{id}/...` — no code path ever mints a public or signed URL for one of these files; `GET /admin/applications/{profile_id}/documents/{document_id}` streams the bytes straight through the FastAPI response, gated by `require_admin`.
- A normal user's own `GET /profiles/me` / any other profile-read endpoint never returns document content, and never returns another user's documents at all — `list_documents`/`get_document_content` are always scoped to the caller or gated behind `require_admin`.

## 4. Item 4 — status model

`profiles.verification_status` (`PENDING` / `APPROVED` / `REJECTED` / `ACTIVE`), enforced at the database level by a `CHECK` constraint (`profiles_verification_status_check`). `FARMER` and `ADMIN` are always `ACTIVE`; `VETERINARIAN`/`PARA_VET`/`OFFICIAL` start `PENDING` and only an admin action moves them to `APPROVED` or `REJECTED`. `SUSPENDED` was left out, as the spec allows, since nothing in Phase 2 needs it yet.

## 5. Item 5 — login/route behavior

Enforced in **two independent layers**, per the spec's explicit requirement not to rely on hidden frontend navigation alone:

- **Backend**: `require_role(...)` — the single dependency every role-gated dashboard/case/write endpoint in the project already used — now also 403s any caller whose `verification_status` isn't `ACTIVE`/`APPROVED`, returning the exact required PENDING message verbatim, or a rejection message otherwise. This blocks API access regardless of what the UI does.
- **Frontend**: `ProtectedRoute` redirects a `PENDING`/`REJECTED` profile to `/account-status` before any role-specific route ever renders, for every route it guards. `AccountStatusPage` shows the exact required PENDING message (verbatim), or the rejection status plus reason when present, and lets the user upload more documents or sign out — no dashboard is reachable behind it. An `APPROVED`/`ACTIVE` profile goes straight to its role's dashboard (`postAuthPath` → `roleHomePath`), with no intermediate approval page. Farmers keep their Phase 1 immediate access unchanged.

## 6. Item 6 — real ADMIN role and account

- `ADMIN` was added to the `profiles_role_check` database constraint and to the `Profile` output model, but — as noted in §2 — deliberately excluded from `VALID_ROLES`, so it can never be chosen at signup by a farmer, vet, para-vet, or official, and stays fully distinct from `OFFICIAL`/`GOVERNMENT_OFFICIAL`.
- A real admin account was provisioned directly against Supabase Auth (not a frontend-only check): an `auth.users` row with a bcrypt-hashed password (via the `pgcrypto`/`extensions.crypt` + `gen_salt('bf')` pattern), a companion `auth.identities` row, and a `public.profiles` row with `role = 'ADMIN'`, `verification_status = 'ACTIVE'`.
  - Email: `ydineshreddy8@gmail.com`
  - Password: `admin123`
- Verified functionally just now: exactly 1 row in `auth.users`, exactly 1 `ADMIN` profile, and (from the original provisioning check) `extensions.crypt('admin123', encrypted_password) = encrypted_password` returned `true` — this is a real, working credential against the project's actual auth architecture, not an assumption.

## 7. Item 7 — admin verification dashboard

- Backend: `app/routers/admin.py`, five endpoints, all behind `require_admin`:
  - `GET /admin/applications?status=` — list, optionally filtered to `PENDING`/`APPROVED`/`REJECTED`, newest first, restricted to `VETERINARIAN`/`PARA_VET`/`OFFICIAL` rows only (farmers and the admin itself never appear here).
  - `GET /admin/applications/{id}` — single application detail.
  - `GET /admin/applications/{id}/documents/{document_id}` — streams one document's bytes.
  - `POST /admin/applications/{id}/approve` — sets `APPROVED`, records `reviewed_by`/`reviewed_at`.
  - `POST /admin/applications/{id}/reject` — sets `REJECTED` with an optional reason shown back to the applicant.
- `ApplicationSummary` carries everything the spec lists: name, email, phone, requested role, address district/state, vet/para-vet service areas + primary district, official department/designation/jurisdiction district, professional ID number, document metadata list, status, rejection reason, submission/review timestamps.
- Frontend: `AdminApplicationsPage` — status filter tabs, one card per application showing all of the above, a document viewer (fetches the private blob through the backend and opens it in a new tab via `URL.createObjectURL`, never a stored link), and Approve/Reject actions (reject accepts an optional free-text reason). Reachable only via the `ADMIN`-only route `/admin/applications`, wired into `App.tsx`'s `RoleRoute` allow-list.

## 8. Item 8 — security review

Reviewed directly against the code (not just inferred from tests):

- **Farmers can't reach professional/admin features**: every vet/para-vet/official/admin route depends on `require_role`/`require_admin`, keyed on the caller's own `profiles.role` from a server-verified Supabase Auth token — a farmer's token simply doesn't satisfy any of those role checks.
- **Pending/rejected professionals can't reach dashboards**: `require_role`'s `_ACCESS_GRANTED_STATUSES = ("ACTIVE", "APPROVED")` check blocks every such endpoint at the API layer regardless of role match; `ProtectedRoute` blocks the same case in the UI before any dashboard route renders.
- **Normal users can't reach verification documents**: `/profiles/me/documents` is scoped to `current.user_id` only; the only endpoint that can read another user's document content is `GET /admin/applications/.../documents/...`, gated by `require_admin`.
- **Only ADMIN can approve/reject**: both endpoints depend on `require_admin`; no other router or service function mutates `verification_status`.
- **ADMIN can't be self-selected**: `VALID_ROLES` (the signup-time allow-list) excludes `ADMIN`; the only way an `ADMIN` profile can exist is the direct database provisioning done in §6.
- **Users can't manipulate role/status directly**: `ProfileUpdate` (the payload for `PUT /profiles/me`, the only self-service profile-write endpoint) has exactly three fields — `full_name`, `preferred_language`, `phone_number` — no `role`, no `verification_status`, no `rejection_reason` field exists on that model at all, so there is nothing for a client to even attempt to set.
- **GOVERNMENT_OFFICIAL stays separate from ADMIN**: the project's government-official role is `OFFICIAL`, a `PROFESSIONAL_ROLES` member subject to the same PENDING→APPROVED gate as vets/para-vets; `ADMIN` is a distinct role on its own branch of every check above, and no code path ever treats the two as interchangeable.

## 9. Item 9 — no dummy/demo accounts

- The reset in §0 removed every previously-existing account, including any prior demo Farmers/Vets/Para-vets/Officials/admin.
- No code path in this codebase auto-creates a demo/seed account on startup or on any request. The one seeding script that exists, `backend/scripts/seed_demo.py` (Phase 1-era dev utility), requires an explicit `--yes` command-line flag (`argparse`, `required=True`-equivalent guard) before it writes anything, is not imported or invoked by the FastAPI app, and was not run during Phase 2. It remains available only as a manually-invoked dev tool, clearly separate from the running application.
- No new demo accounts of any role were created as part of this phase; the only account in the database is the real `ADMIN` login from §6.

## 10. Item 10 — tests and build

- **Backend**: added `backend/tests/test_phase2_verification_and_admin.py` (31 new tests) covering: farmer/vet/para-vet/official signup status transitions, the required `professional_id_number` validation, document upload (success, empty file, wrong content type, unknown type, farmer-rejected, own-application-only), the admin workflow (list/filter, get, approve, reject, reject-then-reapprove, unknown-profile 404, non-professional-role 404), and eight direct `require_role`/`require_admin`/`require_profile` gate tests (active-allowed, approved-allowed, pending-blocked, rejected-blocked, wrong-role-blocked, admin-allowed, non-admin-blocked, profile-without-role-check-still-requires-existence). Fixed 7 pre-existing tests whose fixtures needed a `professional_id_number` value added after that field became required for professional roles.
  - Ran just now: **310/310 tests pass** (full suite, including the 31 new ones).
  - The sandbox has no network access to PyPI, so `fastapi` itself cannot be installed here; a minimal, explicitly-documented, import-only stub (`/tmp/pystubs/fastapi/`) was added purely so `app/auth/dependencies.py` and the new routers could be imported and their async functions exercised directly in tests, following the same pattern already used for the pre-existing `supabase` stub. This is sandbox-only test infrastructure — a real environment with `pip install fastapi` needs none of it, and nothing under `app/` depends on it.
- **Frontend**: attempted `npm install` to run `tsc -b && vite build` — blocked by the same sandbox restriction Phase 1 hit (`403 Forbidden` from `registry.npmjs.org`; no `node_modules` present and none can be installed here). This was not silently skipped: every new/changed frontend file was manually reviewed line-by-line against the backend it calls (endpoint paths, field names, and Pydantic/TypeScript type shapes for `ApplicationSummary`, `VerificationDocument`, and the document-upload payload all match exactly), and every `t('...')` call site — including the dynamic ones (`admin.status.${s}`, `admin.roleLabel.${role}`, `auth.documents.type.${type}`) — was checked programmatically against the locale files. `en.json`, `hi.json`, and `te.json` were independently verified to contain exactly the same 795 keys as each other, with all new Phase 2 keys (`auth.signup.professionalIdNumberLabel`/`professionalIdNumberPlaceholderVet`/`professionalIdNumberPlaceholderOfficial`/`documentsTitle`/`documentsSubtitle`/`documentsContinue`, the new `auth.documents.*` and `auth.accountStatus.*` sections, and the new top-level `admin.*` section) added to all three in lockstep. No `tsc`/`vite build` run could be completed in this sandbox, and that limitation is stated here rather than claimed as passing.

## 11. Files changed (Phase 2)

**Database (live Supabase project `xuzwmqmzeksmmhdvdawo`)**: full user-data reset (§0); admin account provisioned directly; migration `phase2_verification_and_admin_schema` (new `profiles` columns `email`/`verification_status`/`rejection_reason`/`professional_id_number`/`reviewed_by`/`reviewed_at`, new `profiles_verification_status_check`, widened `profiles_role_check` to include `ADMIN`, new `verification_documents` table + index, new private `verification-documents` Storage bucket).

**Backend**: `app/models/profile.py`, `app/services/profile_service.py`, `app/auth/dependencies.py`, `app/models/verification.py` (new), `app/services/verification_service.py` (new), `app/routers/admin.py` (new), `app/routers/profiles.py`, `app/main.py`, `tests/fake_supabase.py`, `tests/test_phase2_verification_and_admin.py` (new), plus fixture fixes in `tests/test_final_bugfix_pass.py`, `tests/test_profile_model.py`, `tests/test_seed_demo_script.py`.

**Frontend**: `src/types/index.ts`, `src/api/apiClient.ts`, `src/components/RoleCoverageFields.tsx`, `src/components/VerificationDocumentUploader.tsx` (new), `src/pages/SignupPage.tsx`, `src/context/AuthContext.tsx`, `src/utils/roleHome.ts`, `src/pages/FinishSetupPage.tsx`, `src/pages/AccountStatusPage.tsx` (new), `src/pages/AdminApplicationsPage.tsx` (new), `src/components/ProtectedRoute.tsx`, `src/App.tsx`, `src/i18n/en.json`, `src/i18n/hi.json`, `src/i18n/te.json`.

## 12. Deferred to Phase 3

- Deleting the 2 leftover `report-media` Storage objects that raw SQL cannot remove (needs Storage-API access — a project owner can do this from the Supabase dashboard in a few seconds).
- `SUSPENDED` account status (explicitly optional/future in the spec).
- Running an actual `tsc`/`vite build` (blocked by sandbox network policy, not attempted-and-failed — should be run in a normal environment before shipping).

**Phase 2 is stable. Stopping here per the spec's instruction.**
