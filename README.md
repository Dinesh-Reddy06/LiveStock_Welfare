# 🐄 SIH 2026 — Livestock Health Surveillance & Early Warning System

A multilingual livestock health surveillance and decision-support platform that helps **farmers, veterinarians, para-vets, and veterinary officials** identify health risks early, prioritize cases, and monitor emerging livestock health patterns.

> **Note:** This system is designed for surveillance, triage, early warning, and decision support. It does **not diagnose diseases or replace veterinary professionals**.

> **About this document:** it describes what the system actually does today, in the present tense. Where something is deliberately *not* implemented, it says so rather than describing an intention as a feature.

---

## 📌 Overview

Livestock diseases can spread rapidly, particularly in rural communities where access to veterinary services and timely information may be limited.

This platform provides a digital workflow for:

- 🧑‍🌾 Farmers to report livestock health problems
- 🩺 Veterinarians and para-vets to review and manage cases
- 📊 Officials to monitor regional livestock health trends
- 🛡️ Admins to verify professional accounts before they gain access
- 🚨 Early detection of unusual patterns across locations and time
- 🌐 Multilingual access for users
- 📱 Responsive use across mobile, tablet, and desktop devices

The system combines **individual case triage** with **community-level surveillance**, and keeps those two things strictly separate — see [The individual / community separation](#-the-individual--community-separation), which is the single most important design rule in this codebase.

---

## 🎯 Key Objectives

1. Improve the speed and accessibility of livestock health reporting.
2. Help prioritize cases based on severity and risk indicators.
3. Identify unusual clusters of similar health reports.
4. Provide farmers with safe, non-diagnostic next-step guidance.
5. Help veterinarians manage incoming cases efficiently.
6. Provide officials with regional surveillance and trend information.
7. Support multilingual and low-connectivity environments.

---

## 👥 Roles

| Role | How an account is created | What they see |
|---|---|---|
| `FARMER` | Self-signup, immediately active | Own animals, herds, reports, local weather |
| `VETERINARIAN` | Self-signup → **admin verification required** | Case queue for their districts, diagnostics, escalation |
| `PARA_VET` | Self-signup → **admin verification required** | Field case queue for their districts, field visit notes |
| `OFFICIAL` | Self-signup → **admin verification required** | Community surveillance for their jurisdiction only |
| `ADMIN` | Provisioned directly in the database — never selectable at signup | Verification queue for professional applications |

A `PENDING` or `REJECTED` professional cannot reach any dashboard. This is enforced both in the route guard and, independently, at the API layer (`require_role`), so hiding a nav link is never the only thing standing between a user and data they should not have.

A prior `FIELD_WORKER` role was fully removed — code, database constraint, and seed data — and must not be reintroduced.

---

## 🧩 Core Features

### 🧑‍🌾 Farmer Portal

- Registration and authentication
- Livestock and herd management
- Health issue reporting with symptom selection, affected counts and mortality
- Optional health-report photo uploads
- Individual urgency assessment with the specific reasons behind it
- Safe next-step guidance
- Report history
- Local weather and a weather-linked livestock health advisory

### 🩺 Veterinarian Portal

- Incoming case queue, scoped to their registered districts
- High-risk reports first
- Case detail with submitted photos
- Case status updates and follow-up notes
- Diagnostic referrals to registered labs/facilities
- Escalation of a case to an official

### 🧰 Para-Vet Portal

- Field case queue, scoped to their registered districts
- Field visit notes recorded against a case without changing its clinical status
- Vaccination and treatment records

### 📊 Official Surveillance Dashboard

- Jurisdiction-scoped summary counts and alert queue
- Community early-warning alerts, each with the signals that produced it
- Case escalations from veterinarians
- Trends & analytics: reports over time, severity mix, top symptoms, animal types, worst-affected locations
- **India-wide geospatial risk map** with National → State → District → Village drill-down
- **Environmental & weather trends** across the same window as the disease trends

### 🛡️ Admin Verification

- Queue of professional applications with submitted identity/registration documents
- Approve or reject with a reason
- Documents are private: they are served through short-lived signed URLs to admins only

---

## 🧠 Individual Triage

When a farmer submits a health report, the triage engine evaluates:

- Reported symptoms and their severity weights
- Number of affected animals
- Mortality, both absolute and as a proportion
- The proportion of the farmer's own group that is affected
- How long symptoms have persisted

It produces an explainable urgency level:

| Level | Meaning |
|---|---|
| 🟢 **LOW** | Continue observation and follow the provided guidance |
| 🟡 **MEDIUM** | Worth a closer look; guidance provided |
| 🟠 **HIGH** | Veterinary assessment is recommended |
| 🔴 **URGENT** | Prompt veterinary attention is recommended |

Every level comes with the list of rules that fired, in plain language. The engine is **rule-based and explainable** — there is no model, no training data, and nothing that cannot be traced to a specific threshold in `backend/app/services/triage_engine.py`.

---

## 🚨 Community Early Warning

Reports are also analysed collectively to identify unusual patterns. The engine considers:

- **Independent reporters** — how many *separate households* are reporting
- **Symptom concordance** — do those households report overlapping symptoms
- **Affected population** — animals affected across the location
- **Mortality** — unusual mortality across multiple households
- **Baseline comparison** — is recent reporting elevated against this location's own history
- **Persistence** — how many distinct days the activity spans
- **Severity concentration** — a cluster of individually severe cases

```text
Normal Activity
      ↓
Independent households reporting
      ↓
Corroborating symptoms / mortality / persistence
      ↓
Possible Cluster
      ↓
Veterinary / Official Attention
```

A detected cluster is a **potential early warning requiring investigation**. It is never a confirmed outbreak.

---

## ⚖️ The individual / community separation

This is the rule the surveillance engine exists to enforce, and it is worth stating plainly because getting it wrong was a real bug in an earlier version of this system.

**Community risk counts independent reporters, never reports.**

One farmer filing three reports is one household. Before this rule was enforced, three reports from a single farm raised a MEDIUM community alert for the whole village — a false positive that would have sent officials to investigate an outbreak that did not exist. Under the current engine that same input produces:

- **URGENT** individual triage for that farmer — their animals really are in trouble, and
- **no community alert at all** — a score of exactly zero, because nothing corroborates it.

Reaching a community alert requires `MIN_INDEPENDENT_REPORTERS` separate households. A farmer with many seriously affected animals can and should receive a high individual risk level without turning their village red.

The same rule holds all the way up the geospatial rollup: a village's risk is driven by independent households, and a district is not the sum of its villages' severity — what makes something a district-level concern is **spread**, so the district score has an explicit term for how many separate villages are affected.

This separation is covered by a dedicated test file (`backend/tests/test_individual_vs_community.py`) precisely so it cannot regress quietly.

---

## 🏗️ System Architecture

```text
┌───────────────────────────────────────────────────────┐
│   Farmers / Veterinarians / Para-Vets / Officials     │
└─────────────────────────┬─────────────────────────────┘
                          │
                          ▼
┌───────────────────────────────────────────────────────┐
│         React + Vite Progressive Web App              │
│                                                       │
│  • TanStack Query cache (shared, cache-first)         │
│  • Route-level code splitting + idle preloading       │
│  • Service worker app shell                           │
│  • i18n: English / Hindi / Telugu                     │
└─────────────────────────┬─────────────────────────────┘
                          │ REST
                          ▼
┌───────────────────────────────────────────────────────┐
│                  FastAPI Backend                      │
│                                                       │
│  • JWT verification + role dependencies               │
│  • In-process TTL cache (token identity, profile,     │
│    locations, jurisdictions)                          │
│  • Triage Engine        (pure, rule-based)            │
│  • Surveillance Engine  (pure, rule-based)            │
│  • Location canonicalization against India ref. data  │
│  • Jurisdiction scoping pushed into SQL               │
│  • Weather service (Open-Meteo, cached, best-effort)  │
└─────────────────────────┬─────────────────────────────┘
                          │
                          ▼
┌───────────────────────────────────────────────────────┐
│               Supabase / PostgreSQL                   │
│   Database  •  Auth  •  File Storage (private)        │
└───────────────────────────────────────────────────────┘
```

The `service_role` key lives only on the backend and is never sent to the frontend. Row Level Security is enabled with no policies (deny-all) on every table; all access goes through the backend, which does its own authorization.

---

## ⚡ Performance architecture

This project targets weak rural connections, where a single round trip can cost a few hundred milliseconds. Performance is therefore a correctness concern, not a polish item. Four things do the heavy lifting:

**1. The client caches, and never refetches on tab focus.**
A single shared TanStack Query cache backs every screen (`frontend/src/api/queryClient.ts`). `refetchOnWindowFocus` is **off**: returning to the tab must never re-request everything on screen, because the cached data is still perfectly good. Navigating back to a visited page inside the freshness window renders instantly and issues no request at all. Reconnecting after a dropout *does* refresh — that is a real reason to.

**2. Authentication costs nothing per request.**
Verifying a token and loading the caller's profile used to be two Supabase round trips on *every single API call* — a floor under every request in the app. Both are now cached in-process (`backend/app/core/cache.py`), with the token cache bounded by the JWT's own `exp` so a cached identity can never outlive its token.

**3. Queries are scoped in SQL, not in Python.**
Every official endpoint pushes jurisdiction into the query (`_scoped`) instead of fetching whole tables and filtering afterwards, location lookups are batched and cached rather than run once per row, and independent reads run in parallel where they genuinely do not depend on each other.

**4. Each role downloads roughly its own share of the app.**
Routes are code-split (`frontend/src/routes.ts`), so a farmer never downloads the official analytics screens, the India risk map, or the admin verification queue. Splitting alone would trade one problem for another — a network stall on every navigation — so the current role's chunks are warmed during **idle time** after first paint, skipped entirely on Data Saver or a 2G connection. In practice the chunk is already in memory by the time a nav link is tapped.

There is exactly **one** full-screen loading state left in the application: the cold-start splash, shown once while we establish whether there is a session and whose profile it belongs to. Everything after that loads in place — the header and navigation never disappear, and a route chunk that is still arriving shows a shaped placeholder inside the shell rather than a full-page "Loading…".

---

## 📍 Locations & address handling

Community surveillance only works if two farmers in the same village resolve to the *same* location row. Free-text addresses do not do that on their own: `nellore`, `Nellore ` and `NELLORE` are three different strings and were becoming three different villages, splitting a real cluster into invisible fragments.

The system now:

- Ships a **canonical India reference dataset** (36 states/UTs, 778 districts, centroids, and common aliases) at `backend/app/data/india_admin.json`. It is a replaceable snapshot, documented as such.
- Offers **dependent State → District dropdowns** at registration, so those two fields cannot be misspelled at all.
- Accepts **free-text village names**, then normalizes and canonicalizes them before matching, so spelling and case variations reuse the existing village rather than creating a new one.
- Enforces a **normalized uniqueness constraint** on `locations` — added only *after* the existing data was safely canonicalized and duplicates merged.
- Keeps a `locations_merge_audit` table holding a pre-merge snapshot of every absorbed row, so a merge can be reviewed or undone by hand.

Duplicate locations are **never merged by similarity heuristics**. A merge requires canonical/reference/geographic evidence or an explicit administrative correction. Village names that merely look alike (`kandakur` / `kandukur`) are left as separate places, because they may well be separate places.

### Identity, not text

Canonicalization fixes spelling. It cannot fix the harder problem: **two different real villages that share a name.** There is more than one Gandamguda in Ranga Reddy district, and while case eligibility was decided by comparing address text, a vet serving one of them was being offered cases from the other. No amount of normalization closes that gap, because the two strings are genuinely identical.

So the system separates two questions that were previously conflated:

| | Answers | Stored on |
|---|---|---|
| **`village_id`** | *Which place is this?* — eligibility and administrative matching | The shared `locations` row, `vet_service_areas`, the report |
| **latitude / longitude** | *Where exactly?* — precision and distance ranking | The **person's** profile, or the **report** — never the shared row |

`village_id` points at a `villages` gazetteer built from **OpenStreetMap via the Overpass API**, fetched at most once per district and cached in the database (`village_fetch_log` records each fetch). A district's villages are resolved *inside* the state's area, because district names repeat across India too. When Overpass is unreachable, the picker degrades to place names already present in `locations` rather than failing.

Case assignment compares ids, and **the id answer is final** — a miss does not fall through to comparing names, since that would reinstate the exact bug. The name path survives only for one side having no id at all: a professional who registered before the gazetteer existed, or a hamlet OpenStreetMap has never mapped. Those keep working and retire themselves naturally.

### Pins

A coordinate a person drops themselves is stored as `USER_PINNED` and outranks every geocoded tier (`EXACT` → `DISTRICT` → `STATE`). It is written to the record that collected it — a farmer's profile, a vet's profile (their **clinic/base**), or a health report (the **incident site**) — and **never** to the `locations` row, because everyone in a village shares that row and the next person to register would overwrite it.

A report carries its own structured location, defaulted to the farmer's registered one and freely changeable. When a case happens somewhere else, **routing follows the case, not the reporter.**

### Who declares what

- **Farmer** — State → District → Village, plus an optional pin on their farm.
- **Vet / Para-Vet** — State → District, then **up to five service villages ticked from the gazetteer** (stored as rows referencing `village_id`, not a comma-separated string), plus an optional pin on their clinic/base. Service villages mean *"I will handle cases here"*; the base pin means *"this is where I travel from"*. They are deliberately different things.
- **Official** — District only. Their jurisdiction is administrative; there is no point on the ground to pin, and asking for one would imply a precision the role does not have.

### Distance

`haversine_km` returns `None`, never a large sentinel, when either point is missing — "we don't know how far this is" and "this is far away" are different claims, and only one of them would be true. Distance **ranks** candidates that already tied on service-area tier and severity; it never decides who is eligible, and a professional who never pinned a base simply sees the ordering they saw before coordinates existed.

---

## 🗺️ Geospatial risk map

An India-wide map with National → State → District → Village drill-down, on the official section only.

It is a real **Leaflet map over OpenStreetMap raster tiles**, panned and zoomed like any other map. The same Leaflet setup backs the location picker used at registration and on a report, so there is one map implementation in the codebase rather than one per surface.

Two honesty rules govern what it draws:

- **Position.** A location is plotted only where a real coordinate exists, and *how* it is drawn says how precise that coordinate is: a resolved point is a solid disc, a district- or state-level fallback is a dashed hollow ring. A location with no coordinate at all is **listed, never placed** — inventing a plausible position would make a surveillance map lie.
- **Colour.** Severity comes only from the community surveillance engine's own classification, never recomputed from raw counts, so the map cannot contradict the alert queue. Individually severe reports are visible but capped at MODERATE: reaching HIGH or CRITICAL requires an actual community alert, which requires corroboration from more than one farm.

---

## 🌦️ Weather & environmental context

Weather appears in exactly **two** places, and they answer different questions.

| Surface | What it shows |
|---|---|
| **Farmer dashboard** | Current local conditions at the farmer's saved location, plus a weather-linked livestock health advisory ("wet ground may favour foot problems — check feet") |
| **Official Trends & Analytics** | Environmental **trends** across the official's jurisdiction over the same 30-day window as the disease trends, so the two can be read together |

No other page shows weather: not report submission, not vet or para-vet case pages, not profile pages, not any other dashboard or detail page. The backend capability is retained regardless.

Three rules keep this honest:

1. **It is contextual, never diagnostic.** Every item is phrased as possibility and states the reading that raised it. It never says an animal has anything, and it has not read a single health report.
2. **It never feeds triage or surveillance.** Weather cannot move an animal's triage level or a village's community risk. That separation is load-bearing: an outbreak signal must come from reports, not from the fact that it rained.
3. **Nothing is invented.** Readings come from Open-Meteo and are cached in `weather_observations`; a stale-but-real reading is preferred over nothing, and "no data" is shown as "no data". In the trends view, a day with no reading is **omitted, never drawn as zero**, and coverage (how many locations actually have readings) is stated on the card rather than hidden.

---

## 🌐 Multilingual Support

Three languages ship: **English**, **Hindi**, **Telugu**.

Symptoms and other domain values carry stable internal codes and are translated at the presentation layer, so analysis is unaffected by display language. Backend-supplied text that has no translation on file falls back to the backend's own wording rather than disappearing, which means a value added server-side is never silently invisible in the UI.

> The Hindi and Telugu strings should be reviewed by a fluent speaker before any public demo.

---

## 📶 Low-Connectivity Support

- **Cache-first rendering.** Visited screens re-render from cache instantly; see [Performance architecture](#-performance-architecture).
- **Service worker app shell**, so the app opens while offline.
- **Offline report queueing**, with a visible sync status indicator; queued reports are submitted when the connection returns.
- **`networkMode: 'offlineFirst'`** — requests are attempted even when the browser claims to be offline, because `navigator.onLine` is unreliable on these connections, and cached values are shown regardless while it tries.
- **No retry storms.** A 4xx is the server's considered answer and is never retried; only genuine network/5xx failures are, with backoff.

---

## 📷 Health Report Photos

Farmers can optionally attach photographs to health reports. They are uploaded to Supabase Storage in a private bucket and served to authorized viewers through short-lived signed URLs minted fresh on each fetch. Photos are optional; the reporting workflow does not depend on them.

---

## 🤖 AI-Assisted Features

**None, deliberately.** There is no LLM, no model and no training data anywhere in this system.

Triage and early warning are pure rule-based Python with explicit named thresholds, which is why every result can be explained to a farmer or an official in terms of the specific rules that fired. That property is worth more here than any accuracy an opaque model might offer, and it is what makes the engines testable.

---

## 🔐 Safety & Privacy

- The system does not claim to diagnose diseases; veterinary professionals remain responsible for clinical assessment.
- Alerts represent potential risks requiring investigation, never confirmed outbreaks.
- Officials see **aggregate, non-identifying** surveillance data — a contributing-reports table on an alert carries no farmer-identifying fields.
- A farmer's phone number is revealed only to that farmer and to the veterinarian who has claimed their case.
- Verification documents are private and reachable only by admins, through signed URLs.
- No endpoint exposes a browsable directory of other users' addresses.
- Secrets live in environment variables. The Supabase `service_role` key never reaches the frontend; the frontend only ever holds the public anon key.
- Cross-account access returns `404`, not `403` — "don't even reveal it exists".

---

## 🧪 Testing

The backend has **436 automated tests** covering, among other things:

| Area | File |
|---|---|
| Individual vs community separation | `test_individual_vs_community.py` |
| Surveillance engine + official aggregation | `test_surveillance_and_official.py` |
| Triage engine thresholds | `test_triage_engine.py` |
| Location normalization & canonicalization | `test_location_normalization.py` |
| Request caching correctness | `test_request_cache.py` |
| Query counts / N+1 regressions | `test_query_efficiency.py` |
| Weather service cache & degradation | `test_weather.py` |
| Environmental trends aggregation | `test_environmental_trends.py` |
| Notifications, escalation, verification, records | (several) |

Run them from `backend/`:

```bash
pytest
```

`test_query_efficiency.py` is worth calling out: it asserts on the **number of Supabase round trips** a request makes, not just on the values it returns, so a reintroduced N+1 fails a test instead of only showing up as a slow demo.

> **Frontend testing:** there is no automated frontend test suite yet. The TypeScript is checked by `npm run build` (`tsc -b && vite build`) — run that before relying on any frontend change.

---

## 📂 Project Structure

```text
SIH-2026-Livestock/
│
├── frontend/          # React + Vite application
│   └── src/
│       ├── api/         HTTP client, TanStack Query hooks and cache keys
│       ├── components/  shared UI
│       ├── context/     AuthContext (session + profile)
│       ├── i18n/        en / hi / te
│       ├── pages/       one file per screen
│       ├── utils/       code-splitting helper, risk scale, formatters
│       └── routes.ts    the code-split route registry
│
├── backend/           # FastAPI application
│   └── app/
│       ├── auth/        JWT verification, role dependencies
│       ├── core/        config, Supabase client, cache, parallel reads
│       ├── data/        india_admin.json (canonical reference snapshot)
│       ├── models/      Pydantic request/response schemas
│       ├── routers/     thin HTTP endpoints
│       └── services/    triage & surveillance engines, data access
│
├── REBUILD_AUDIT.md   # architecture audit + root-cause analysis
└── README.md
```

---

## ⚙️ Getting Started

### Prerequisites

- Node.js and npm
- Python 3.10+
- A Supabase project

### Frontend

```bash
cd frontend
npm install
cp .env.example .env      # fill in VITE_SUPABASE_URL, VITE_SUPABASE_ANON_KEY, VITE_API_BASE_URL
npm run dev               # http://localhost:5173
```

### Backend

```bash
cd backend
python -m venv .venv
source .venv/bin/activate           # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env                # fill in SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY, SUPABASE_ANON_KEY
uvicorn app.main:app --reload --port 8000
```

Interactive API docs at `http://localhost:8000/docs`; liveness check at `/health`.

> Never commit secrets, API keys, passwords, or private credentials.

---

## 🗄️ Database

PostgreSQL through Supabase. Core tables:

`profiles` · `animals` · `herds` · `health_reports` · `report_symptoms` · `symptoms` · `report_media` · `case_updates` · `diagnostic_referrals` · `case_escalations` · `treatment_records` · `vaccination_records` · `locations` · `locations_merge_audit` · `alerts` · `alert_reports` · `notifications` · `facilities` · `weather_observations` · `verification_documents` · `vet_service_areas` · `official_jurisdictions`

Row Level Security is enabled on every table with **no policies** — a deliberate deny-all. Nothing reaches these tables except the backend, using the `service_role` key, which does its own role and jurisdiction checks. Schema changes are applied as additive migrations.

---

## 🔮 Future Enhancements

- Automated frontend test suite
- An administrative correction mechanism for merging genuinely duplicate locations
- Broader environmental history (the trends view gets richer as observations accumulate)
- Expanded language support and a fluent-speaker review of the existing translations
- Advanced anomaly detection using longer historical baselines
- Additional analytics and visualization

---

## 🏆 Smart India Hackathon 2026

Developed for **Smart India Hackathon 2026**, to demonstrate how digital health surveillance, explainable risk assessment, multilingual interfaces, and community-level pattern detection can support faster and more coordinated livestock health response.

---

## 📄 Project Summary

**SIH 2026 — Livestock Health Surveillance & Early Warning System** combines **individual livestock health triage** with **spatiotemporal analysis of community health reports** — kept rigorously separate — to provide early warnings, actionable guidance, and coordinated veterinary response, on the connections rural users actually have.

---

## 👥 Team

**SIH 2026 Project Team**

---

## 📜 License

Add the project's license information here when finalized.
