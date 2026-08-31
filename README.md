# 🐄 SIH 2026 — Livestock Health Surveillance & Early Warning System

A multilingual livestock health surveillance and decision-support platform designed to help **farmers, veterinarians, field workers, and veterinary officials** identify health risks early, prioritize cases, and monitor emerging livestock health patterns.

> **Note:** This system is designed for surveillance, triage, early warning, and decision support. It does **not diagnose diseases or replace veterinary professionals**.

---

## 📌 Overview

Livestock diseases can spread rapidly, particularly in rural communities where access to veterinary services and timely information may be limited.

This platform provides a digital workflow for:

- 🧑‍🌾 Farmers to report livestock health problems
- 🩺 Veterinarians and field workers to review and manage cases
- 📊 Officials to monitor regional livestock health trends
- 🚨 Early detection of unusual patterns across locations and time
- 🌐 Multilingual access for users
- 📱 Responsive use across mobile, tablet, and desktop devices

The system combines **individual case triage** with **community-level surveillance** to provide actionable information and support coordinated veterinary response.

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

## 🧩 Core Features

### 🧑‍🌾 Farmer Portal

- User registration and authentication
- Livestock and herd management
- Health issue reporting
- Symptom selection and severity information
- Number of affected animals and mortality reporting
- Optional health-report photo uploads
- Individual urgency assessment
- Safe next-step guidance
- Report history
- Relevant alerts and advisories

### 🩺 Veterinarian / Field Worker Portal

- View incoming health cases
- Prioritize high-risk reports
- Review case details and submitted photos
- Update case status
- Add investigation and follow-up information
- Respond to potential health clusters

### 📊 Official Surveillance Dashboard

- Regional livestock health monitoring
- Health-report trends
- Possible cluster visualization
- Alerts and early warnings
- Risk-pattern analysis
- Information to support coordinated response

---

## 🧠 Individual Triage

When a farmer submits a health report, the system evaluates relevant indicators such as:

- Reported symptoms
- Severity
- Number of affected animals
- Mortality
- Other relevant risk factors

The system produces an explainable urgency level:

| Level | Meaning |
|---|---|
| 🟢 **Monitor** | Continue observation and follow the provided guidance |
| 🟠 **Veterinary Attention** | Veterinary assessment is recommended |
| 🔴 **Urgent** | Prompt veterinary attention is recommended |

The triage engine is designed to provide **explainable, rule-based risk assessment** rather than unsupported disease diagnosis.

---

## 🚨 Community Early Warning

Individual reports can also be analyzed collectively to identify unusual patterns.

The early-warning engine considers factors including:

- **Location** — proximity of reports
- **Time** — changes in reporting frequency
- **Symptoms** — similarity between reported symptoms
- **Scale** — number of reports and affected animals
- **Severity** — increase in serious cases
- **Mortality** — unusual mortality patterns

For example:

```text
Normal Activity
      ↓
Increasing Reports
      ↓
Suspicious Pattern
      ↓
Possible Cluster
      ↓
Veterinary / Official Attention
```

A detected cluster represents a **potential early warning requiring investigation**. It does not represent a confirmed disease outbreak.

---

## 🏗️ System Architecture

```text
┌───────────────────────────────────────────┐
│       Farmers / Veterinarians /           │
│       Field Workers / Officials           │
└─────────────────────┬─────────────────────┘
                      │
                      ▼
┌───────────────────────────────────────────┐
│        React Responsive Web App           │
│          / Progressive Web App             │
└─────────────────────┬─────────────────────┘
                      │
                      │ REST APIs
                      ▼
┌───────────────────────────────────────────┐
│            FastAPI Backend                 │
│                                           │
│  • Authentication & Authorization         │
│  • API Validation                         │
│  • Business Logic                         │
│  • Health Reports                         │
│  • Triage Engine                           │
│  • Early Warning Engine                   │
│  • Alerts & Case Management               │
└─────────────────────┬─────────────────────┘
                      │
                      ▼
┌───────────────────────────────────────────┐
│          Supabase / PostgreSQL             │
│                                           │
│  • Database                               │
│  • Authentication                         │
│  • File Storage                           │
└───────────────────────────────────────────┘
```

---

## 🛠️ Technology Stack

| Layer | Technology |
|---|---|
| Frontend | **React** |
| Backend | **FastAPI + Python** |
| Database | **PostgreSQL** |
| Authentication | **Supabase Auth** |
| File Storage | **Supabase Storage** |
| API Communication | **REST API** |
| Decision Logic | **Python-based rule/risk engine** |

---

## 🌐 Multilingual Support

The initial interface supports:

- 🇬🇧 English
- 🇮🇳 Telugu
- 🇮🇳 Hindi

The application is designed so additional languages can be introduced without changing the underlying health-reporting and analysis logic.

Health symptoms can be displayed in different languages while maintaining standardized internal identifiers for consistent analysis.

---

## 📶 Low-Connectivity Support

The platform is designed with rural and low-connectivity environments in mind.

The intended workflow is:

```text
             INTERNET AVAILABLE
                    │
                    ▼
             Submit Report
                    │
                    ▼
              Backend / DB
```

When connectivity is unavailable:

```text
             NO INTERNET
                  │
                  ▼
          Store Report Locally
                  │
                  ▼
       Connection Becomes Available
                  │
                  ▼
           Synchronize Data
```

Offline synchronization is implemented progressively after the core online workflow is established.

---

## 📷 Health Report Photos

Farmers and field workers can optionally attach photographs to health reports.

The intended workflow is:

```text
Photo
  ↓
React Application
  ↓
Supabase Storage
  ↓
Report Reference
  ↓
Authorized Veterinarian
```

Photos are optional; the health-reporting workflow does not depend on them.

---

## 🌦️ Environmental Context

Weather and environmental information can be incorporated as additional context for surveillance.

Potential factors include:

- Temperature
- Rainfall
- Humidity
- Sudden environmental changes

Environmental data is treated as a **supporting risk factor**, not evidence of a confirmed disease outbreak.

---

## 🤖 AI-Assisted Features

AI can be incorporated where it provides practical value, such as:

- Understanding free-text symptom descriptions
- Multilingual assistance
- Summarizing health reports for veterinarians
- Supporting user interaction

The core triage and early-warning logic remains **explainable and independently functional**.

The system is not dependent on an LLM for disease diagnosis or core decision-making.

---

## 🔐 Safety & Privacy

The system follows a decision-support approach:

- It does not claim to diagnose diseases.
- Veterinary professionals remain responsible for clinical assessment.
- Alerts represent potential risks requiring investigation.
- Sensitive credentials and secrets should be stored using environment variables.
- Access to cases and uploaded files should be controlled according to user roles.

---

## 🧪 Testing

The system is tested incrementally as individual components are developed.

Important scenarios include:

### Normal Activity

A small number of unrelated health reports over time.

### Increasing Activity

A gradual increase in reports within a region.

### Suspicious Cluster

Multiple similar reports occurring within a nearby geographical area over a short period.

### Other Tests

- Authentication and authorization
- API validation
- Database integration
- Frontend–backend communication
- Case management
- Photo upload
- Alert generation
- Offline synchronization when implemented

---

## 🚀 Demo Workflow

The SIH demonstration can showcase the complete workflow:

```text
Farmer Login
     ↓
Submit Livestock Health Report
     ↓
Report Stored
     ↓
Individual Triage
     ↓
Urgency Assessment
     ↓
Safe Guidance
     ↓
Additional Reports
     ↓
Community Pattern Analysis
     ↓
Possible Cluster Detected
     ↓
Alert Generated
     ↓
Veterinarian / Official Dashboard
```

Realistic simulated data can be used to demonstrate community-level pattern detection when sufficient real-world data is unavailable.

---

## 📂 Project Structure

The project follows a modular frontend/backend architecture.

```text
LiveStock_Welfare/
│
├── frontend/          # React application
│
├── backend/           # FastAPI application
│
├── database/          # Database-related resources
│
├── docs/              # Project documentation
│
├── .gitignore
├── README.md
└── ...
```

> The exact structure may evolve as implementation progresses.

---

## ⚙️ Getting Started

### Prerequisites

Make sure the following are installed:

- Node.js and npm
- Python 3.x
- Git
- A Supabase project

### Clone the Repository

```bash
git clone https://github.com/Dinesh-Reddy06/LiveStock_Welfare.git
cd LiveStock_Welfare
```

### Frontend

```bash
cd frontend
npm install
npm run dev
```

### Backend

```bash
cd backend
python -m venv venv
```

Activate the virtual environment.

**Windows:**

```powershell
venv\Scripts\activate
```

**Linux/macOS:**

```bash
source venv/bin/activate
```

Install dependencies:

```bash
pip install -r requirements.txt
```

Start the FastAPI server:

```bash
uvicorn main:app --reload
```

### Environment Variables

Create the required environment configuration for the frontend and backend.

Do **not** commit secrets, API keys, passwords, or private credentials to the repository.

---

## 🗄️ Database

The application uses **PostgreSQL through Supabase**.

Core data concepts include:

- Users and roles
- Farmers
- Veterinarians / field workers
- Officials
- Animals and herds
- Health reports
- Symptoms
- Locations
- Vaccination records
- Alerts
- Case investigations and updates

The database schema should remain consistent with the application's workflows and relationships.

---

## 🔮 Future Enhancements

Potential future improvements include:

- Advanced anomaly detection using historical data
- Expanded language support
- Improved offline synchronization
- Weather and environmental integrations
- Additional analytics and visualization
- AI-assisted report summarization
- Mobile/PWA enhancements
- Integration with additional veterinary and livestock data sources

---

## 🏆 Smart India Hackathon 2026

This project is being developed as part of **Smart India Hackathon 2026 (SIH 2026)**.

The goal is to demonstrate how digital health surveillance, explainable risk assessment, multilingual interfaces, and community-level pattern detection can support faster and more coordinated livestock health response.

---

## 📄 Project Summary

**SIH 2026 — Livestock Health Surveillance & Early Warning System** is a multilingual platform that combines **individual livestock health triage** with **spatiotemporal analysis of community health reports** to provide early warnings, actionable guidance, and coordinated veterinary response.

---

## 👥 Team

**SIH 2026 Project Team**

---

## 📜 License

Add the project's license information here when finalized.
