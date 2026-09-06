# SIH-2026 Livestock Health Surveillance — Phase 1 Final Report

Scope: Phase 1 of 3 ("Core Location, Persistence, Performance and Role Coverage"), per `SIH_2026_PHASE_1_CORE_FIXES.txt`. All 13 items addressed below. Per the standing instruction, work stopped at the end of Phase 1 — no Phase 2/3 item (professional verification/admin workflows, global dead-code/comment cleanup) was started.

No `.env`/`.env.example` files exist anywhere in the project; none were touched. No dummy/demo accounts were created. No live Supabase credentials are available in this sandbox — all backend testing runs against the existing in-memory fake (`backend/tests/fake_supabase.py`).

---

## 1. Root cause and fix — address persistence

**Root cause:** `app/auth/dependencies.py`'s `get_current_user` (which backs `GET /profiles/me` and every `current.profile` used across the API) built its `Profile` object directly from the raw `profiles` row: `Profile(**profile_row.data)`. The `profiles` table has no `address` column — only a `location_id` foreign key — so this bypassed the join to `locations` entirely and Pydantic silently defaulted `address` to `None`.

The asymmetry this produced: `POST /profiles/me` (signup) returned a fully populated address, because profile creation *did* go through `profile_service.row_to_profile()`, which performs the join. Every subsequent read of the same profile — refresh, re-login, navigation — went through `get_current_user` instead and came back with `address: null`, even though `location_id` and the underlying `locations` row were saved correctly. The address was never actually lost; it just wasn't read back consistently.

**Fix:** `get_current_user` now calls the same `profile_service.row_to_profile()` used by create/update, so every code path resolves address the same way. This is a real backend fix, not a frontend workaround. Verified by `test_reference_and_profile_location.py`'s `ProfileAddressPersistenceTestCase`, which exercises signup → simulated logout/login → refresh → navigation and asserts the address survives each hop.

## 2. Root cause and fix — slow/permanent loading

**Root cause:** `ProtectedRoute`, `FinishSetupPage`, and the `RoleHome` routing logic in `App.tsx` all treated "profile fetch still in flight" the same as "confirmed: no profile exists yet." On slower connections or re-renders, this could redirect a user into the finish-setup flow (or spin indefinitely) while their real profile was still being fetched, and a slow or superseded fetch could resolve after a newer one and overwrite fresher state.

**Fix:** two changes, no arbitrary timeouts:
- A new `profileLoading` state (separate from "profile is null") in `AuthContext`, so routing code can distinguish "still loading" from "loading finished, no profile."
- A `profileRequestSeq` ref-based sequence guard around the async profile fetch/create calls in `AuthContext.tsx`, so a stale response can never overwrite a fresher one (classic race-condition guard, no polling/timeout involved).
- Effect cleanup (`cancelled` guard pattern) added where a component could otherwise set state after unmount mid-fetch.

Pages no longer depend on an address being present/edited before they finish loading — loading state now resolves purely from whether the fetch has completed, not from data completeness.

## 3. Location/service/jurisdiction behavior ("prototype location rule")

Registered address/coverage/jurisdiction is now captured **exactly once**, at signup, and is **display-only** thereafter:

- `ProfileCreate` requires role-appropriate coverage fields at signup (village/block/district/state address for everyone; `primary_district` + `service_areas` for Vet/Para-Vet; `primary_district` + `department` + `designation` for Official).
- `ProfileUpdate` no longer accepts `address` or any coverage/jurisdiction field at all — it only carries `full_name`, `preferred_language`, `phone_number`. There is no code path left that can re-point or re-edit a registered address, service area, or jurisdiction after signup.
- The old "PUT service-areas / PUT jurisdictions" endpoints and the previous pass's "auto-fold own district into coverage, additively" behavior were removed, replaced by explicit one-time registration (`geo_service.register_vet_coverage` / `register_official_jurisdiction`), called once from `profile_service.create_profile`.
- No dropdown or lookup is ever built from other users' saved locations; each profile's address is entered as free text and stored in its own dedicated `locations` row (`geo_service.get_or_create_location`, dedupes only on an exact match of the same address, never cross-referenced against other users for display).

**Farmer (item 4):** signup collects Village/Block(optional)/District/State + mandatory phone, saved as the permanent default location. Profile displays it read-only. Reporting still offers "use my saved location" vs. "report from a different location," and the different-location path uses independent free-text fields that never touch the saved profile address (verified in `test_final_bugfix_pass.py` and the farmer-signup tests in `test_phase1_coverage_registration.py`/`test_final_bugfix_pass.py`).

**Vet (item 7):** signup collects name/email/password/phone, registered address, one primary district, and 1–5 service-area villages. Max-5 is enforced on the backend (`geo_service.register_vet_coverage` raises a 422 `ServiceAreaError` and writes nothing if more than 5 are submitted — atomic, no partial writes) and on the frontend form. Villages are deduped case/whitespace-insensitively; a blank district or zero effective villages is rejected. Profile displays registered address/district/service areas, no editing affordance exists.

**Para-Vet (item 9):** uses the exact same registration model and the same `vet_service_areas` table/`register_vet_coverage` function as Vet (role is simply `PARA_VET` instead of `VETERINARIAN`), so it inherits identical validation, persistence, and display-only behavior for free. Field-visit/intervention recording was extended with structured categories — vaccination, first-aid, and a new "other treatment" category with a required free-text detail — each of which creates a real row in the existing `treatment_records` table (no schema change needed; `care_service.create_treatment` already generalized over treatment type) and is reflected in the animal's health history the same way existing treatment types already were. Existing field-visit functionality (notes, prior categories) is preserved unchanged.

**Official (item 10):** registration collects name/email/password/phone, department, designation, registered address, and one jurisdiction district (state is part of the registered address). Maximum one district is enforced structurally — `register_official_jurisdiction` always replaces-all rather than accumulating, and only a single district value is accepted per call. Profile displays these fields read-only; surveillance/case/risk views (`official_service.get_geospatial_risk`, case listings) are scoped to the registered jurisdiction district.

## 4. Vet/Para-Vet case filtering and priority (item 8)

Implemented as a single pure function, `geo_service.location_priority(primary_district, service_areas, covered_districts, case_district, case_village)`, used identically by both Vet and Para-Vet case listing:

- **Tier 2 (highest):** case village exactly matches one of the caller's registered service-area villages, within their primary district (case/whitespace-insensitive match).
- **Tier 1 (visible, lower priority):** same district as the caller's primary district but not an exact service-area match; also used as the fallback tier for a district nobody has explicitly registered coverage for, and for a case whose location couldn't be resolved to a district at all (never silently hidden).
- **Excluded:** case is in a district outside the caller's primary district *and* that other district is one someone else has explicitly registered coverage for.
- **Unscoped legacy account:** always tier 1, for backward compatibility with any pre-Phase-1 seeded account.

Case lists sort by location priority first, then severity/urgency, then creation time, matching the spec's recommended ordering. This replaced separate, slightly inconsistent Vet/Para-Vet filtering logic with one shared, directly-unit-tested function (26 focused tests in the new `test_phase1_coverage_registration.py`, plus existing higher-level coverage in `test_geo_routing.py` and `test_para_vet_and_care_records.py`).

## 5. Weather fallback (item 5)

The working weather integration was left untouched except for the required fallback addition. `WeatherSnapshot` gained a `source: "EXACT" | "DISTRICT" | "STATE"` field. `weather_service._get_or_fetch_snapshot()` now falls back, in order:

1. **EXACT** — the caller's own registered location has a real observation.
2. **DISTRICT** — no reading at the exact location, but another location sharing the same district has a recent one; that genuine reading is borrowed (never fabricated), tagged `source="DISTRICT"`, and the freshest available neighbor is preferred.
3. **STATE** — no reading anywhere in the district; the same borrowing logic widens to the state.
4. **Unavailable** — only when there is no real reading anywhere in the district or state; the UI shows a genuine "weather unavailable" state, never invented data.

The farmer's own weather always uses their saved registration location as the basis for this chain, per the spec. `EnvironmentalContextCard` and `FarmerWeatherCard` were updated to show an "approximate — nearest district/state reading" hint whenever `source !== "EXACT"`, so the UI is honest about what it's displaying rather than presenting a borrowed reading as if it were local. 7 new backend tests cover both fallback tiers, freshness ordering, and the "own stale reading still wins over a fresher neighbor" precedence rule.

## 6. Symptom translation fix (item 6)

Symptom and symptom-category enum values (e.g. `FEVER`, `LOSS_OF_APPETITE`) were leaking into the UI as raw keys after a language switch, because some display sites called `t()` without the corresponding translation key existing for that locale. Fixed using the existing i18n architecture (no new translation mechanism introduced): every symptom code (28) and symptom category (8) now has a real `symptom.*` / `symptomCategory.*` key in all three locale files, and `utils/symptomLabels.ts` uses `t(key, { defaultValue: humanize(code) })` so any future missing key degrades to a humanized label instead of a raw enum string, in any language. Internal enum/API values are unchanged — only display labels were added/fixed. Verified: all 743 pre-existing + newly-added keys checked programmatically against every `t('...')` call site in the frontend, confirming zero remaining unresolved keys, and `en.json`/`hi.json`/`te.json` verified to contain exactly the same 747 keys (after later additions) with no drift.

## 7. Files, schema, and migrations changed

**Backend code changed:**
- `app/auth/dependencies.py` — `get_current_user` now uses `profile_service.row_to_profile()` (item 1 fix).
- `app/models/profile.py` — `ProfileCreate` role-conditional required fields (`primary_district`, `service_areas`, `department`, `designation`); `ProfileUpdate` no longer accepts address/coverage fields.
- `app/services/profile_service.py` — `create_profile` registers coverage once via `geo_service`; `update_profile` no longer touches address/coverage; `row_to_profile` reads registered coverage back from its source-of-truth tables.
- `app/services/geo_service.py` — `register_vet_coverage`, `register_official_jurisdiction`, `get_primary_district`, `location_priority` (new); legacy `set_vet_districts`/`set_official_districts` retained only as low-level seeding helpers still used by the production seed script and older tests.
- `app/models/weather.py`, `app/services/weather_service.py` — `WeatherSnapshot.source` field and district/state fallback borrowing (item 5).
- `app/routers/*` — removed the PUT service-areas/jurisdiction endpoints that used to allow post-signup editing.
- Frontend: `AuthContext.tsx` (loading race fix), `ProtectedRoute.tsx`, `FinishSetupPage.tsx`, `RoleCoverageFields.tsx`, `SignupPage.tsx`, `EnvironmentalContextCard.tsx`, `FarmerWeatherCard.tsx`, `types/index.ts` (`WeatherSource` type, `Profile` coverage fields), `en.json`/`hi.json`/`te.json`.

**Schema/migration deltas — UPDATE (2026-09-06): applied and verified against the live Supabase project.** The original report above was written without live database access and could only *predict* these deltas from the fake-backed test suite; that prediction has now been checked against the actual project (`xuzwmqmzeksmmhdvdawo`) and confirmed correct in every particular. See the dedicated **Live Database Verification** section near the end of this report for the full before/after schema, the exact migrations applied, and functional proof they work. Summary: `profiles.department`/`profiles.designation` were genuinely missing and have been added; `vet_service_areas.village` was genuinely missing and has been added; the live `vet_service_areas` table genuinely had a `UNIQUE(vet_id, district)` constraint that would have silently broken multi-village registration, and it has been widened to `UNIQUE(vet_id, district, village)`. No changes were needed to `official_jurisdictions`, `weather_observations`, `treatment_records`, or `locations` — confirmed against the live schema, not just the code.
- Authorization: confirmed no endpoint exposes another user's address or a database-wide location selector; report incident location (`health_reports.location_id`, entered independently per report) remains fully independent of a profile's saved `location_id`, per the requirement in item 11.

## 8. Tests and build results

**Backend — genuinely executed:** `python3 -m unittest discover -s tests -p "test_*.py"` (system `python3`, which has `pydantic`/`pydantic-settings`/`python-dotenv` preinstalled; no `pytest` binary needed since all tests are plain `unittest.TestCase`).

```
Ran 279 tests in 0.530s
OK
```

279/279 passing, run just before writing this report. This includes 10 pre-existing tests that broke against the new Phase 1 models (all individually diagnosed and fixed with correct fixtures/assertions, never silenced) plus new coverage added specifically for this phase: a new `test_phase1_coverage_registration.py` (26 tests: vet coverage registration incl. max-5 enforcement/dedup/rejection cases, official jurisdiction registration, `get_primary_district`, and the full `location_priority` tiering matrix), 6 new weather-fallback tests, 4 new "other treatment" field-visit tests, and updated fixtures across `test_profile_model.py`, `test_final_bugfix_pass.py`, `test_seed_demo_script.py`, `test_geo_routing.py`, `test_reference_and_profile_location.py`.

**Frontend — could not be executed, disclosed honestly:** `frontend/node_modules` does not exist in this sandbox and could not be installed — `npm install` (both networked and `--offline`/`--prefer-offline`) fails because the sandbox's network egress policy hard-blocks `registry.npmjs.org` outright ("Host not in allowlist"), and no packages are cached locally. Per the environment's rules, this block was not routed around. A best-effort partial signal was attempted via a globally-installed standalone `tsc`, but its output was dominated by module-resolution noise across every file (including untouched ones) rather than real type errors, so it was judged unreliable and is **not** being reported as a pass or fail. In its place, every changed/added frontend file was manually reviewed line-by-line for type/prop/context-shape consistency (`types/index.ts`, `AuthContext.tsx`, `ProtectedRoute.tsx`, `SignupPage.tsx`, `FinishSetupPage.tsx`, `RoleCoverageFields.tsx`, `App.tsx`'s `RoleHome`, `MyProfilePage.tsx`, `EnvironmentalContextCard.tsx`, `FarmerWeatherCard.tsx`), and all i18n keys were checked programmatically against every call site. **This is an honest limitation, not a claim that the frontend build passed** — a real `npm run build` / `tsc -b` should be run in an environment with registry access before this phase is considered fully closed out.

## 9. Deferred to Phase 2/3 (intentionally, per the standing scope limit)

- Professional/admin verification workflows (not part of Phase 1's 13 items).
- Global dead-code and comment cleanup (explicitly reserved for Phase 3 by the spec).
- Running an actual `npm run build`/`tsc` frontend check in an environment with package-registry access, to close out the one incomplete half of item 12.
- ~~Applying the schema/migration deltas to a real Supabase project~~ — **done, see below.** Live Supabase access became available after this report was first written; the deltas predicted in section 7 have now been applied and verified against the actual project.

---

## Addendum (2026-09-06): Live Database Verification

This addendum was produced after live Supabase access became available, specifically to verify the schema predictions this report made when it was first written. Per instruction: the real schema was inspected first (via `list_tables`, `pg_constraint`, `information_schema.columns` — never guessed), no data was deleted, no users were reset, and no Phase 2 functionality was started.

**Live project:** `xuzwmqmzeksmmhdvdawo` ("Dinesh-Reddy06's Project", `ap-southeast-2`, Postgres 17.6). 8 migrations already on record, most recently `drop_field_worker_role` and `add_notification_related_entity_links` from 2026-08-30 — none of them had added the columns Phase 1's code needs.

### 1. `public.profiles` — department / designation

**What already existed:** `id, full_name, role, preferred_language, location_id, created_at, phone_number`. Neither `department` nor `designation` existed.

**What was missing:** both columns. `profile_service.create_profile` already writes `payload.department`/`payload.designation` into its insert dict — against the live table (before this fix) that insert would have silently been rejected or ignored those keys, meaning Official signups could never actually persist department/designation to a real database. This is a genuine, real-world manifestation of the risk this report flagged in section 7 when it was first written.

**Migration applied:** `add_department_designation_to_profiles`
```sql
ALTER TABLE public.profiles
  ADD COLUMN IF NOT EXISTS department text,
  ADD COLUMN IF NOT EXISTS designation text;
```
Both nullable — existing rows (including the pre-existing demo Officials) are unaffected; no data touched, nothing deleted.

### 2. `public.vet_service_areas` — service-area villages

**What already existed:** `id, vet_id, district, created_at` only — **no `village` column at all.** Live data before the fix: 5 rows, each one row per vet, one district per row, no village information — i.e. the live table had never actually stored a service-area village for any vet, despite `register_vet_coverage` in `geo_service.py` already being written to insert `{"vet_id", "district", "village"}` per village.

**What was missing:** the `village` column itself, plus (see #3) a constraint that would have rejected multi-village inserts even once the column existed.

**Migration applied:** `add_village_to_vet_service_areas_and_relax_unique`
```sql
ALTER TABLE public.vet_service_areas ADD COLUMN IF NOT EXISTS village text;
```
Nullable — the 5 pre-existing legacy rows now read as `village = NULL`, which `geo_service.get_service_area_villages`/`location_priority` already treat as the pre-Phase-1 "unscoped" compatibility case, so no existing behavior regresses.

### 3. The old `UNIQUE(vet_id, district)` constraint — confirmed present, and confirmed dangerous

Direct inspection of `pg_constraint` confirmed the live table had `vet_service_areas_vet_id_district_key: UNIQUE (vet_id, district)`. This is exactly the risk flagged (as a hypothesis) in the original report: with this constraint in place, the *second* service-area village registered for the same vet in the same district would fail the insert outright — Phase 1's "1 to 5 service areas within one district" requirement could never have worked against the live database as it stood.

**Fix applied** (same migration as #2):
```sql
ALTER TABLE public.vet_service_areas DROP CONSTRAINT IF EXISTS vet_service_areas_vet_id_district_key;
ALTER TABLE public.vet_service_areas
  ADD CONSTRAINT vet_service_areas_vet_id_district_village_key
  UNIQUE (vet_id, district, village);
```
The constraint is widened, not removed: exact duplicate rows are still rejected, but up to 5 distinct villages under one district per vet are now permitted, matching the application logic that has been in place since the earlier part of this phase.

**Functional proof, not just a schema check:** after applying the migration, two rows were inserted for a real existing vet (`Dr. Kavya Nair`) — same `vet_id`, same district, two different villages — which succeeded (would have raised a unique-violation under the old constraint). Both rows were then deleted immediately; this was a verification step only, not real data, and no other row in the database was touched.

### 4. Other tables — confirmed unchanged and not needing changes

`official_jurisdictions` (`id, official_id, district, created_at`, `UNIQUE(official_id, district)`) already matches what `register_official_jurisdiction` needs — it only ever writes one row per official. `weather_observations`, `treatment_records`, `locations`, and every other table Phase 1 touches were re-confirmed against the live schema and require no changes, matching what the code-level review had already found.

One pre-existing, out-of-scope observation (not touched, and not required by Phase 1): `official_jurisdictions`'s `UNIQUE(official_id, district)` doesn't by itself stop the database from holding two *different*-district rows for one official — that "at most one district" invariant is currently enforced only at the application layer (`register_official_jurisdiction`'s delete-then-insert-one). It happens not to matter today because no code path other than that function writes to the table. Flagging it for awareness only — changing it isn't part of Phase 1's checklist and wasn't applied here.

`get_advisors(security)` was run after the migrations: all findings are pre-existing (RLS enabled without explicit policies on every table — expected, since the backend always talks to Supabase through the service-role admin client and enforces authorization in the FastAPI layer, not via RLS policies; a mutable search_path on one trigger function; leaked-password protection disabled on Auth). None of these were introduced by today's changes, and none are part of what was asked to be verified here.

### Post-migration confirmation

Re-queried `information_schema.columns` and `pg_constraint` after applying both migrations: `profiles` now has `department text NULL` and `designation text NULL`; `vet_service_areas` now has `village text NULL` and is constrained by `UNIQUE (vet_id, district, village)` instead of the old two-column key. Backend test suite re-run after the migrations for regression safety: **279/279 still passing** (expected — those tests run against the in-memory fake, not the live DB; this rerun simply confirms nothing else was disturbed).

### Verdict

**Yes — Phase 1's database requirements are now fully satisfied against the live Supabase project.** Every gap this report originally predicted from code-only inspection was confirmed to be real once live access was available, and every one of them has been fixed with an additive, non-destructive migration: no table was dropped, no column was removed, no row was deleted (other than the two temporary verification rows created and removed in the same step), and no user was reset. The backend code and the live schema are now in agreement for every Phase 1 item.

No other work outside the 13 listed items was started, per the "STOP after Phase 1 is stable" instruction.
