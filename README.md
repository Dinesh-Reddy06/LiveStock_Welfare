# SIH 2026 — Livestock Health Surveillance & Early Warning System

## IMPORTANT: READ THIS ENTIRE DOCUMENT BEFORE WRITING OR CHANGING ANY CODE

You are helping build an SIH 2026 project. This project has already been planned and designed conceptually. **Do not redesign the project, replace the architecture, introduce an unrelated technology stack, or make assumptions that conflict with this document.**

Your role is to act as a disciplined senior full-stack development partner and help implement the project incrementally.

---

## 1. PROJECT OVERVIEW

We are building a **multilingual livestock health surveillance and decision-support system**.

The system helps:

- Farmers report animal health problems.
- Farmers understand how urgent a situation may be and receive safe next-step guidance.
- Veterinarians view and manage reported cases.
- Veterinary officials monitor regional health patterns.
- The system identify unusual clusters of similar reports across time and location for early warning.

### Critical principle

This system **does NOT diagnose diseases and does NOT replace veterinarians**.

It is an:

> Early-warning, surveillance, triage, and decision-support system.

The core project has two parallel capabilities:

### A. Individual Triage

When a farmer submits a health report, the system assesses factors such as:

- Symptoms
- Severity
- Number of animals affected
- Mortality
- Other relevant risk indicators

The system produces an explainable urgency level such as:

- Monitor
- Needs Veterinary Attention
- Urgent

It then provides safe, non-diagnostic next-step guidance.

### B. Community Surveillance / Early Warning

At the same time, the system analyzes reports collectively.

It looks for unusual patterns involving:

- Location proximity
- Time
- Similar symptoms
- Number of affected animals
- Severity
- Mortality

Example:

Normal pattern:

> A few fever reports spread across several weeks.

Potential unusual pattern:

> Many similar reports from nearby villages within a short period.

The system should flag this as a **possible cluster requiring veterinary attention**, not claim that a specific disease outbreak has been diagnosed.

---

## 2. FIXED TECHNOLOGY STACK

### Frontend

**React**

Build a responsive web application/PWA suitable for:

- Mobile use by farmers
- Laptop/desktop use by veterinarians
- Dashboard use by officials

Use standard modern React tooling and a maintainable component structure.

**Do NOT use:**

- Flutter
- Dart
- React Native
- Any mobile framework that replaces our React web frontend
- Any unnecessary frontend framework that changes our planned architecture

**Do not introduce a new stack without explicitly explaining why and asking for approval first.**

---

### Backend

**FastAPI + Python**

FastAPI is responsible for:

- REST APIs
- Business logic
- Authentication integration
- Database interaction
- Individual Triage Engine
- Farmer Guidance generation
- Community Early Warning / Cluster Detection Engine
- Alerts and workflow management

Keep the backend modular and maintainable.

---

### Database, Authentication, and Storage

**Supabase + PostgreSQL**

Supabase should provide:

- PostgreSQL database
- Authentication
- Storage for optional health-report photos/files

**IMPORTANT: DATABASE FIRST**

The PostgreSQL database structure has already been designed and created in Supabase.

**Before writing application code, give the user the option to connect the existing Supabase project.**

Ask for the required Supabase connection/configuration details and guide the user through connecting the existing project.

Then:

1. Inspect the existing database schema.
2. Understand the tables, relationships, constraints, and existing data.
3. Confirm how the application will use the existing schema.
4. Preserve the existing database structure unless a change is explicitly discussed and approved.

**DO NOT:**

- Create a completely new database if the existing one can be connected.
- Silently replace existing tables.
- Drop tables.
- Perform destructive migrations.
- Invent a different schema without checking the existing Supabase database first.

If the existing schema needs clarification, **stop and ask before changing it**.

The database structure and project design should remain consistent with our previously planned entities, including concepts such as:

- Users and roles
- Farmers
- Veterinarians / field workers
- Officials
- Herds / animals
- Health reports
- Symptoms
- Locations
- Vaccination records
- Alerts
- Case updates / investigations

Use the actual existing Supabase schema as the source of truth.

---

## 3. CORE SYSTEM ARCHITECTURE

The intended architecture is:

```
FARMER / VET / FIELD WORKER / OFFICIAL
        ↓
REACT FRONTEND / RESPONSIVE PWA
```

Features include:

- Health reporting
- Role-based screens
- Optional photo upload
- Multilingual UI
- Offline data capture where implemented

```
        ↓
FASTAPI BACKEND
```

Responsibilities include:

- APIs
- Validation
- Business logic
- Individual Triage Engine
- Farmer Guidance
- Community Early Warning Engine
- Alert generation

```
        ↓
SUPABASE
```

- PostgreSQL
- Authentication
- Storage

The backend may also later connect to:

- Weather/environment APIs
- Optional AI services where genuinely useful

**Do not put core decision-making responsibility entirely inside an LLM.**

The triage and outbreak/cluster logic must remain explainable and implemented primarily as our own Python-based logic.

---

## 4. DEVELOPMENT PHILOSOPHY

Follow this order:

```
WORKING CORE PRODUCT
→ SMART SURVEILLANCE
→ EXTERNAL INTEGRATIONS
→ OPTIONAL AI ENHANCEMENTS
→ POLISH & PRESENTATION
```

Do not overengineer early.

Do not add AI merely because this is an AI coding environment.

Do not add machine learning unless there is appropriate data and a genuine reason to use it.

Start with an explainable:

- Rule-based system
- Risk scoring
- Statistical/spatiotemporal pattern detection

Later, ML-based anomaly detection may be explored if suitable historical data becomes available.

---

## 5. DEVELOPMENT PHASES

### PHASE 0 — EXISTING PROJECT AND DATABASE INSPECTION

Before implementing features:

1. Inspect the current repository.
2. Explain the current project structure.
3. Check whether any code already exists.
4. Ask the user for Supabase connection details/configuration.
5. Connect to the existing Supabase project when the user is ready.
6. Inspect and document the existing database schema.
7. Confirm that the existing schema aligns with the application workflow.

**STOP AND CONFIRM**

Before major code generation, provide a short implementation plan describing:

- What exists already
- What will be built first
- How the frontend, backend, and database will connect

Wait for confirmation if there is any uncertainty.

---

### PHASE 1 — DESIGN THE SOLUTION

Preserve and implement the existing project approach.

The solution should support the complete:

```
REPORT → ANALYZE → GUIDE → ESCALATE
```

workflow.

Define and implement the workflow for the major users:

**Farmer**

- Login/authentication
- Manage basic livestock/herd information
- Submit health reports
- Select symptoms
- Provide severity/affected animal information
- Optionally upload photos
- Receive urgency assessment and guidance
- View relevant alerts

**Veterinarian / Para-vet / Field Worker**

- View incoming cases
- Prioritize high-risk reports
- Review case information and photos
- Update case status
- Add investigation or follow-up information
- Respond to possible clusters where appropriate

**Official**

- View surveillance dashboard
- Monitor regional trends
- View alerts and possible clusters
- Understand risk patterns
- Support coordinated response

---

## 6. PHASE 2 — SYSTEM DESIGN

Before building everything at once, organize the system properly.

### Frontend Design

Create a clear React application structure.

Plan:

- Pages/routes
- Shared components
- Role-based dashboards
- Forms
- API services
- Authentication handling
- State management only as needed
- Responsive layouts

The UI should prioritize clarity and usability over unnecessary visual complexity.

Farmers may have limited technical familiarity and may use mobile devices, so health reporting must be simple.

### Backend Design

Organize FastAPI into clear modules, for example:

- API routes
- Schemas/models
- Services
- Database access
- Authentication/authorization
- Triage engine
- Early warning engine
- Alert logic

Avoid putting the entire application into one large file.

### API Design

Define APIs before blindly connecting everything.

Typical areas may include:

- Authentication/user profile
- Health reports
- Animals/herds
- Symptoms
- Case management
- Alerts
- Dashboard/surveillance data

Use the existing database schema and application requirements as the source of truth.

---

## 7. PHASE 3 — BUILD THE CORE APPLICATION

Build incrementally.

### Step 1: Project Foundation

Set up the React frontend and FastAPI backend cleanly.

Ensure:

- Frontend runs independently
- Backend runs independently
- Environment variables are properly handled
- Secrets are never committed to Git
- Clear setup instructions exist

### Step 2: Supabase Integration

Connect the existing Supabase project.

Integrate:

- PostgreSQL
- Authentication as planned
- Storage for optional photos

Confirm the connection works before building large amounts of functionality on top of it.

### Step 3: Backend Core

Implement:

- Database connectivity
- API validation
- Role-aware access where needed
- Core CRUD operations required by the application

### Step 4: Individual Health Reporting

Implement the farmer health-reporting flow end-to-end:

```
Frontend form
    ↓
FastAPI API
    ↓
Validation
    ↓
Existing Supabase PostgreSQL database
    ↓
Triage evaluation
    ↓
Guidance returned to the user
```

Build and test this complete vertical slice before moving on.

---

## 8. INDIVIDUAL TRIAGE ENGINE

The Individual Triage Engine should be implemented in Python and should be explainable.

It should evaluate relevant inputs such as:

- Reported symptoms
- Severity
- Number of animals affected
- Mortality
- Other approved risk indicators

It should produce a clear urgency category.

Example categories:

- MONITOR
- VETERINARY_ATTENTION
- URGENT

The output should also contain explainable reasoning internally so we can demonstrate why a report received a particular urgency level.

The system must not say:

> "Your animal has disease X."

Instead, guidance should be phrased safely, for example:

> "Multiple animals are affected. Please contact a veterinary professional and monitor other animals for similar symptoms."

Keep medical/veterinary recommendations non-diagnostic and aligned with the project's decision-support role.

---

## 9. COMMUNITY EARLY WARNING ENGINE

The second major technical component is community surveillance.

When health reports arrive, the system should analyze patterns across reports.

Consider factors such as:

**Location** — Are reports occurring in the same or nearby areas?

**Time** — Are similar reports increasing unusually within a short period?

**Symptoms** — Are similar symptom patterns appearing repeatedly?

**Scale** — How many animals and reports are affected?

**Severity and Mortality** — Are serious cases increasing?

Start with an explainable approach using:

- Rules
- Risk scores
- Statistical thresholds
- Time-based analysis
- Location-based grouping/clustering

The engine should produce:

- Normal activity
- Suspicious pattern
- Possible cluster / early warning

Alerts should be explainable and traceable to the underlying reports and conditions.

---

## 10. FRONTEND REQUIREMENTS

The previous implementation failed primarily because the frontend became unnecessarily complicated and moved away from the intended stack.

This time:

**Use React only for the frontend.**

Keep the frontend:

- Clean
- Modular
- Responsive
- Easy to debug
- Easy for a student team to understand

Do not generate a huge complicated frontend all at once.

Build screen-by-screen and test each major workflow.

Suggested major areas:

**Public/Auth**

- Login
- Registration if required
- Language selection

**Farmer**

- Dashboard
- Report health issue
- Animal/herd records
- Report history
- Guidance and alerts

**Veterinarian**

- Case list
- Priority cases
- Case details
- Investigation/update workflow

**Official**

- Surveillance dashboard
- Trends
- Possible clusters
- Alerts

The frontend must communicate with FastAPI through clearly defined APIs.

Avoid directly scattering database queries throughout React components unless there is a deliberate and approved Supabase integration requirement.

---

## 11. MULTILINGUAL SUPPORT

Initial target languages:

- English
- Telugu
- Hindi

The interface should be designed so additional languages can be added later.

Important design principle:

The UI may display symptoms in different languages, but the system should use standardized internal symptom identifiers/codes where appropriate.

For example:

- FEVER
- WEAKNESS
- COUGH

This allows reports from different language interfaces to be analyzed together.

Do not make language support an afterthought that requires rewriting the application later.

---

## 12. OFFLINE / LOW-CONNECTIVITY SUPPORT

The application is intended to eventually support low or unreliable connectivity.

Use a practical store-and-forward approach:

**Online:** Submit data to the backend normally.

**Offline:** Save report data locally and synchronize when connectivity returns.

Do not attempt to build an overly complex synchronization system before the core online workflow works.

First build:

1. Working online application
2. Clear data flow
3. Then offline capture and synchronization

---

## 13. OPTIONAL PHOTO UPLOAD

Farmers or field workers may optionally attach photos to health reports.

Use Supabase Storage if appropriate.

The workflow should be:

```
Frontend upload
    ↓
Secure storage
    ↓
Store the relevant reference/path according to the existing database design
    ↓
Authorized veterinarian can view the image
```

Photo upload must be optional. The core health-reporting workflow should work without photos.

---

## 14. WEATHER AND ENVIRONMENTAL CONTEXT

Weather/environmental data can later be used as a supporting factor.

Potential factors include:

- Temperature
- Rainfall
- Humidity
- Sudden environmental changes

Weather data should **increase or contextualize attention**, not be treated as proof of a disease outbreak.

Do not build this before the core reporting and early-warning workflow is working.

---

## 15. OPTIONAL AI FEATURES

AI/LLMs may be used only when they provide genuine value.

Possible future uses:

- Understanding free-text symptom descriptions
- Multilingual assistance
- Summarizing reports for veterinarians

However:

- AI must not replace the core triage engine.
- AI must not be responsible for unsupported diagnosis.
- AI features should be modular and optional.
- The core system must work without an LLM.

Do not introduce AI APIs prematurely.

---

## 16. ALERTS AND ROLE-BASED RESPONSE

Different users receive different information.

**Farmers** receive:

- Urgency level
- Safe next-step guidance
- Relevant advisories

**Veterinarians** receive:

- New cases
- High-priority cases
- Possible cluster information
- Case investigation information

**Officials** receive:

- Regional surveillance information
- Trends
- Cluster alerts
- Information useful for planning and response

---

## 17. TESTING STRATEGY

Do not wait until the end to test.

Test each module as it is built.

Eventually test scenarios such as:

**Normal activity** — A small number of unrelated reports over time.

**Increasing activity** — Reports gradually increase.

**Suspicious cluster** — Many similar reports appear nearby within a short time.

The system should demonstrate a progression similar to:

```
Normal Activity
→ Increasing Reports
→ Suspicious Cluster
→ Alert
```

Also test:

- Authentication and authorization
- API validation
- Database integration
- Frontend-backend communication
- Photo upload if implemented
- Offline → online synchronization when implemented

---

## 18. DEPLOYMENT

Deployment comes after the core application works.

Likely approach:

- React frontend: suitable static/web hosting platform
- FastAPI backend: suitable Python/backend hosting platform
- Database/Auth/Storage: Supabase

Do not force all components onto one platform if that creates unnecessary complexity.

Keep deployment configuration documented and reproducible.

---

## 19. SIH DEMO REQUIREMENTS

The final project should support a reliable end-to-end demonstration.

A good demo flow should eventually show:

1. Farmer logs in.
2. Farmer submits a livestock health report.
3. Report is stored in the system.
4. Individual Triage Engine evaluates urgency.
5. Farmer receives safe guidance.
6. Multiple simulated reports are added.
7. Community Early Warning Engine detects an unusual pattern.
8. A possible cluster/alert appears.
9. Veterinarian or official views the information through their dashboard.

The project should be demonstrable even if real-world data is limited by using realistic simulated data.

---

## 20. CODE QUALITY RULES

When implementing:

- Prefer simple, understandable code.
- Explain major architectural decisions.
- Do not overengineer.
- Do not create unnecessary microservices.
- Do not introduce a new programming language or framework without approval.
- Keep frontend and backend responsibilities separate.
- Use environment variables for secrets.
- Add clear error handling.
- Add validation.
- Write documentation for setup and major modules.
- Keep commits/changes logically organized when Git is being used.

When changing existing code:

1. Inspect it first.
2. Explain what you found.
3. Make the smallest sensible change.
4. Avoid rewriting working code unnecessarily.

---

## 21. HOW TO WORK WITH THE USER

Work in phases.

Do NOT generate the entire application in one response or one uncontrolled implementation pass.

For each major phase:

1. Explain what will be built.
2. Show the proposed file/module changes.
3. Implement the phase.
4. Explain how to run and test it.
5. Confirm the result before moving to the next major feature.

If something is unclear, ask.

If a technology choice conflicts with this README, ask before proceeding.

---

## 22. FIRST TASK — DO THIS NOW

Before writing major application features:

1. Read this entire README.
2. Inspect the existing repository.
3. Summarize the current project state.
4. Ask the user whether they are ready to connect the existing Supabase project.
5. Provide clear options/instructions for connecting Supabase securely.
6. Once Supabase is connected, inspect the existing PostgreSQL schema.
7. Summarize the actual schema and relationships.
8. Compare it against the project workflow in this README.
9. Identify any gaps or questions WITHOUT making destructive changes.
10. Propose the exact Phase 1 / first implementation plan.

**Do not start inventing a new project architecture.**

**Do not introduce Dart, Flutter, or another replacement frontend stack.**

**The target stack is React + FastAPI + Python + existing PostgreSQL/Supabase.**

Build carefully, incrementally, and keep the project understandable by the student team.

---

## ONE-LINE PROJECT SUMMARY

A multilingual livestock health surveillance platform that combines individual case triage with spatiotemporal analysis of community health reports to provide early warnings, actionable guidance, and coordinated veterinary response.
