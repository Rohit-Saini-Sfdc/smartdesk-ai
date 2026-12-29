# SmartDesk AI — Intelligent IT & HR Operations Agent

![Status](https://img.shields.io/badge/Status-Completed-16A34A?style=flat-square)
![Release](https://img.shields.io/badge/Release-v1.0.0-2563EB?style=flat-square)
![Tests](https://img.shields.io/badge/Tests-73%2F73%20Passing-0891B2?style=flat-square)
[![Live App](https://img.shields.io/badge/Live%20Demo-Streamlit%20Cloud-FF4B4B?style=flat-square)](https://smartdesk-ai-novatech.streamlit.app/)

**Live App:** https://smartdesk-ai-novatech.streamlit.app/ *(Streamlit Community Cloud + live GitHub Issues ticketing)*

**SmartDesk AI** is an enterprise conversational operations agent designed as a first-line support tier for employee IT and HR services. Built for *NovaTech Solutions* (a fictional 500-employee enterprise SaaS), SmartDesk AI resolves repetitive questions from a curated knowledge base, autonomously escalates unresolvable queries by opening support tickets, and enables employees to track ticket status in real-time.

---

## Core Functions (Initial PRD Scope)

All core capabilities defined in the original Product Requirements Document ([`documents/requirements.md`](documents/requirements.md)):

1. **Curated 50-Policy Knowledge Base & 6 Deliberate Gaps**:
   - Authoritative enterprise documentation across **4 domains**: IT Support (15), HR Policies (15), Onboarding (10), and Payroll & Compensation (10), stored in canonical JSON (`data/knowledge_base/kb_entries.json`) with compiled Markdown files and **6 engineered escalation gaps** (`deliberate_gaps.json`).
2. **Hybrid Retrieval-Augmented Generation (Hybrid RAG)**:
   - Dual-chunking (`policy_body` + synthetic `faq_keywords`) combining dense semantic vector search (**ChromaDB** + OpenAI `text-embedding-3-small`) and sparse lexical search (**BM25Okapi** with custom suffix stemming).
   - Merges results using **Reciprocal Rank Fusion (RRF, $k=60$)** with full Parent Document Resolution and strict source citations (`[Source: HR-01]`) enforcing zero hallucination.
3. **Confidence Gating & Autonomous Escalation**:
   - Computes a calibrated confidence score $[0.0, 1.0]$ (`>= 0.38` gate) and detects out-of-scope queries or deliberate gaps (physical hardware damage, basement parking, 9-month sabbaticals, production AWS root access, visas, lost badges).
   - Refuses to guess and smoothly transitions into the **Ticket Creation Flow**.
4. **Human-in-the-Loop (HITL) Ticket Creation (Write)**:
   - Gathers and validates mandatory fields: Employee Email, Issue Title, Description, Category (`IT Support` or `HR Policies`), and Priority (`Low`–`Critical`).
   - Enforces a two-stage programmatic guardrail (`draft_support_ticket` → interactive approval preview → `create_support_ticket(user_confirmed=True)`).
   - Submits tickets to **GitHub Issues REST API** with automatic **SQLite local fallback**, returning Ticket ID, direct link, and SLA guidance.
5. **Real-Time Ticket Status Tracking & Comments (Read)**:
   - Queries tickets by ID or email (recalled automatically from session memory), handles zero, single, or multiple tickets (`IT-2847`, `HR-1088`, `HR-1092`), displays status (`Open`, `In Progress`, `Resolved`, `Closed`) and technician comments, and appends follow-up notes.
6. **Multi-Turn Session Memory & 3-Tab Streamlit Web App**:
   - Retains employee identity, active ticket drafts, and conversation context across turns inside a 3-tab web app (**Tab 1** Chat + HITL Confirmation Card, **Tab 2** Live Ticket Dashboard, **Tab 3** KB & Eval Explorer), handling greetings and polite conversational flows.
7. **LangSmith Observability & Automated Evaluation Suite**:
   - Live **LangSmith** (`@traceable`) run monitoring, offline graceful failover, quantitative Retrieval (118 queries) & LLM-as-a-Judge Generation (16 queries) benchmarks, and modular pytest coverage.

---

## Additional Functions (Enterprise & Production Extensions)

Capabilities engineered beyond the initial PRD to meet production security, FinOps, resilience, and operational standards ([`documents/guiding_principles.md`](documents/guiding_principles.md)):

1. **Pre-Retrieval RBAC, Ticket Ownership Privacy & 3-Zone Confidence Gate (`src/rag/`, `src/agent/tools.py`)**:
   - **Pre-Retrieval RBAC:** Adds 3 confidential restricted policies (`HR-16` 2026 Compensation Salary Bands, `HR-17` PIP & Termination Playbook, `IT-16` Break-Glass Admin Runbook) with `allowed_roles`, ChromaDB `where={"role_<r>": True}` pre-filtering, **isolated per-role BM25 indexes** (zero IDF leakage), a Sidebar **Simulated SSO Role Selector** (never unlockable via chat text), and `smartdesk_rbac_blocked` audit trails (**0 leaks across 6/6 restricted eval queries**).
   - **Ticket Ownership Privacy:** `check_ticket_status` & `add_ticket_comment` prevent standard `employee` users from viewing or modifying another colleague's ticket ID (`access_denied`), while `hr_staff` / `it_admin` retain full ops visibility.
   - **3-Zone Confidence Gate & Inline-Editable HITL Card:** Classifies retrieval into `High (>= 0.58)`, `Borderline (0.38–0.58 — closest policy + proactive ticket offer)`, and `Low (< 0.38) / Gap / RBAC Blocked`; auto-attaches KB search handoff context into ticket drafts and lets employees edit Title, Category, Priority, Email, and Description directly inside the Tab 1 HITL Confirmation Card before submitting.
2. **Portable App Lock & Session FinOps Caps (`src/access_control.py`)**:
   - Optional secret-backed access gate (`APP_ACCESS_CODE` via constant-time `hmac.compare_digest` + optional `ALLOWED_EMAILS` whitelist) that runs **before** RAG, LLM, or Ticketing initialization (**\$0 spent** by unauthenticated visitors), with a sidebar **🔒 Lock / Sign Out** control.
   - Optional per-session FinOps caps (`MAX_SESSION_COST_USD` / `MAX_SESSION_QUERIES`) to prevent runaway API spend on shared cloud demos.
2. **Pre-Validation Input Security Guardrail (`src/security.py` + `config/security_rules.yaml`) & Strict Off-Topic Deflection**:
   - `< 1 ms`, **zero-LLM-cost** Python pre-validator powered by externalized YAML rules (`config/security_rules.yaml`, overridable via `SMARTDESK_SECURITY_RULES_PATH`, with `enabled` toggles & `reload_rules()`) blocking prompt injections, system-prompt extraction, HITL bypass (`user_confirmed=True`), jailbreaks, secret exfiltration, SQL/XSS/shell payloads, and >4,000-char inputs with structured JSON `smartdesk_security_block` audit logs.
   - Strict IT/HR domain-scope boundary that politely declines unrelated trivia (e.g., pop culture or general knowledge) without answering from LLM world knowledge or opening unnecessary tickets.
3. **Admin Runtime LLM Hot-Swap & Automatic Secondary LLM Failover (`src/agent/config.py`, `src/agent/agent.py`)**:
   - Live **Tab 3** Admin configurator to switch across OpenAI, Google Gemini, Anthropic Claude, Vertex AI, Ollama, or custom LiteLLM endpoints with **`🌐 All Users (App-Wide)`** vs. **`👤 My Session Only`** scope without losing conversation history.
   - Exponential-backoff retry plus **automatic failover to a secondary configured LLM** (`SMARTDESK_FALLBACK_LLM_MODEL`) sharing the same ADK session state.
4. **Live FinOps Cost & Token Transparency**:
   - Extracts real `usage_metadata` tokens (input, output, and embeddings) per turn, calculates exact USD costs (`calculate_turn_cost_usd`), displays per-turn & cumulative session cost/tokens in Tab 1 and the Sidebar, and logs FinOps fields in structured JSON telemetry.
5. **Dynamic Trending FAQs — Rolling 30-Day Window (`src/faq_analytics.py`)**:
   - Groups differently phrased questions by their `#1` matched policy `doc_id` (deduplicated once per session, excluding blocked/escalated queries) to display PII-safe canonical FAQ buttons with hit badges (`3×`) in the Sidebar plus Tab 3 analytics & CSV export.
6. **Closed-Loop 👍 / 👎 Human Feedback & Self-Improvement Flywheel (`src/feedback.py`)**:
   - Inline thumbs-up/down controls under every Tab 1 answer (with failure categories & notes), Tab 3 Admin CSAT dashboard & triage (`New` → `Reviewed` → `Resolved`), CSV export, and one-click **Regression Eval JSON** export.
7. **Zero-Downtime Live Incremental Policy Editing & Re-Indexing (`upsert_document` + `reload_indexes`)**:
   - Tab 3 Admin panel to edit or add policies live, incrementally re-chunking/re-embedding only the modified `doc_id` (~0.4s) and hot-reloading ChromaDB + BM25 with zero server restarts.
8. **Deep-Link Ticket Routing, Host-Aware URLs & GitHub 502 Recovery**:
   - `?tab=tickets&id=...` automatically opens Tab 2 and highlights the requested ticket; SQLite ticket links auto-detect the live origin via `st.context.url` / `APP_BASE_URL` (no hardcoded `localhost`); `GitHubBackend.test_connection()` retries transient 5xx gateway errors automatically.
9. **Multi-Platform Cloud Deployment & OpenTelemetry GCP Observability (`deploy/`, `Dockerfile`)**:
   - Live **Streamlit Community Cloud** deployment (`st.secrets` auto-sync + cold-boot auto-indexing), portable Docker/Compose images, **Vertex AI Agent Engine + Cloud Run** Enterprise Split deployment scripts (Secret Manager wired), and native OpenTelemetry → **GCP Cloud Trace** & structured JSON **Cloud Logging**.
10. **Expanded Verification & Guiding Principles Charter**:
    - 7 formalized engineering principles (`documents/guiding_principles.md`) backed by **71 automated pytest tests** covering pre-retrieval RBAC, ticket ownership privacy, access control, ticketing, ADK tools, failover, FinOps cost math, YAML-backed adversarial security, off-topic refusal, Trending FAQs, feedback triage, live re-indexing, and headless Streamlit `AppTest` UI.

---

## Architecture Overview

```mermaid
flowchart TD
    User([Employee / User]) <--> UI[Streamlit Multi-Tab Web App]
    UI <--> ADK[Google ADK Agent Engine]
    
    subgraph Observability
        ADK -.-> LangSmith[LangSmith Traces & Monitoring]
    end
    
    subgraph CoreAgent [Google Agent Development Kit]
        ADK --> LLM["LiteLlm (OpenAI GPT-4o)"]
        ADK --> Router[Intent Classifier & Multi-Turn State]
        Router --> ToolRAG[search_knowledge_base]
        Router --> ToolDraft[draft_support_ticket]
        Router --> ToolCreate[create_support_ticket]
        Router --> ToolStatus[check_ticket_status]
        Router --> ToolComment[add_ticket_comment]
    end
    
    subgraph RAGLayer [Hybrid Search Engine]
        ToolRAG --> ChromaDB[(ChromaDB Dense Vectors)]
        ToolRAG --> BM25Index[BM25 Sparse Keyword Index]
        ChromaDB & BM25Index --> RRF[Reciprocal Rank Fusion]
        RRF --> Gate{Confidence Gate + Parent Doc Store}
    end
    
    subgraph TicketingLayer [External Integration]
        ToolDraft --> HITL[Human-In-The-Loop Confirmation Card]
        HITL -->|user_confirmed=True| ToolCreate
        ToolCreate --> Adapter[Ticketing Service Adapter]
        ToolStatus --> Adapter
        ToolComment --> Adapter
        Adapter <--> ExtAPI[(GitHub Issues API / Local SQLite Fallback)]
    end
```

---

## Implementation Progress & Verified Benchmarks

| Milestone | Component | Status | Key Verification Metrics |
| :--- | :--- | :--- | :--- |
| **Step 1** | Knowledge Base & Escalation Gaps | ✅ Complete | **53 policies** (50 general + 3 RBAC-restricted) across 4 domains + 6 deliberate escalation gaps |
| **Step 2** | Hybrid RAG Pipeline & Retrieval Eval | ✅ Complete | **99.06%** Hit@1 · **100.0%** Hit@3 · **0.9953** MRR · **100.0%** Gap Recall · **0 RBAC Leaks** (130 queries) |
| **Step 3** | Dual-Backend Ticketing Adapter | ✅ Complete | GitHub Issues REST API (502 retry + live comment sync) + host-aware SQLite failover · **10/10** tests passing |
| **Step 4** | Google ADK Multi-Tool Agent | ✅ Complete | Provider-agnostic LiteLLM · 5 tools + HITL/RBAC/ticket-privacy/security/off-topic guardrails + secondary LLM failover + FinOps cost · **26/26** agent & RBAC tests |
| **Step 5** | Streamlit Multi-Tab Web App | ✅ Complete | Chat + Editable HITL + SSO Role Switcher + 👍/👎 Feedback + 30d Trending FAQs, Ticket Dashboard (`?tab=tickets`), Admin LLM Hot-Swap & Live KB Re-Index, Portable Access Gate · **8/8** UI & access tests |
| **Step 6** | End-to-End Generation Eval & Suite | ✅ Complete | **1.000** Faithfulness · **1.000** Relevancy · **100.0%** Zero-Hallucination · **71/71** pytest passing |
| **Step 7** | Cloud Deployment & Security | ✅ Live on Streamlit Cloud | Live at [smartdesk-ai-novatech.streamlit.app](https://smartdesk-ai-novatech.streamlit.app/) (GitHub Issues + LangSmith + Access Gate) + GCP Vertex AI Agent Engine & Cloud Run scripts ready |

---

## Project Structure

```text
smartdesk-ai/
├── app.py                              # Multi-tab Streamlit web app (Chat, HITL, 👍/👎 Feedback, Admin LLM & Live Re-Index)
├── Dockerfile                          # Production container image for Cloud Run & local Docker
├── docker-compose.yml                  # Local Docker Compose orchestration
├── .env.example                        # Environment template (LLM Providers, GitHub, GCP, LangSmith)
├── readme.md                           # Project overview, benchmarks, quickstart & GCP runbook
├── documents/
│   ├── smartdesk_ai_deck.pptx          # 13-slide Interactive Slide + Live Demo Deck (with speaker notes)
│   ├── overview.md                     # Executive & Technical Demo Guide (12 Mermaid diagrams + 14 live demos)
│   ├── requirements.md                 # Product Requirements Document (PRD)
│   ├── guiding_principles.md           # 7 Core Engineering Principles (Abstraction, OTel, Cost, Resilience, Security, Testing)
│   └── journey.md                      # Chronological progress & Architecture Decisions (AD-01..AD-21)
├── requirements.txt                    # Project dependencies
├── pytest.ini                          # Pytest path & discovery configuration
├── .streamlit/
│   └── config.toml                     # Enterprise light-slate UI theme
├── config/
│   └── security_rules.yaml             # Externalized pre-validation security rules (patterns, toggles, max length)
├── deploy/
│   ├── vertex_agent_app.py             # Vertex AI Agent Engine AdkApp wrapper (GCP Cloud Trace enabled)
│   ├── deploy_vertex_agent.py          # Vertex AI Agent Engine deployment script (Secret Manager wired)
│   └── deploy_cloud_run.sh             # Google Cloud Run Streamlit deployment script (Secret Manager wired)
├── scripts/
│   ├── build_deck.py                   # Generates documents/smartdesk_ai_deck.pptx (13-slide interactive deck)
│   └── generate_kb.py                  # Compiles domain Markdown docs from canonical JSON
├── data/
│   ├── retrieval_eval_report.json      # Step 2 quantitative retrieval benchmark (130 queries incl. RBAC)
│   ├── generation_eval_report.json     # Step 6 LLM-as-a-Judge generation scorecard (16 queries)
│   └── knowledge_base/
│       ├── kb_entries.json             # Canonical master dataset (53 policies: 50 standard + 3 restricted RBAC)
│       ├── deliberate_gaps.json        # 6 intentional escalation test scenarios
│       └── markdown/                   # 53 generated Markdown policy docs
├── src/
│   ├── __init__.py
│   ├── access_control.py               # Portable secret-backed Access Gate (APP_ACCESS_CODE, ALLOWED_EMAILS) & Session FinOps Caps
│   ├── observability.py                # Unified GCP Cloud Trace (OTel), JSON Cloud Logging & LangSmith
│   ├── security.py                     # Pre-validation Input Security Guardrail (prompt injection, jailbreak, SQL/XSS)
│   ├── feedback.py                     # Closed-loop 👍/👎 FeedbackStore (SQLite, triage, CSV & regression eval JSON)
│   ├── faq_analytics.py                # Dynamic 30-day Trending FAQs store (PII-safe doc_id grouping, 1x/session)
│   ├── rag/
│   │   ├── __init__.py
│   │   ├── indexer.py                  # Dual-chunking + incremental upsert_document(), ChromaDB & BM25
│   │   └── hybrid_retriever.py         # Dual search, RRF fusion, dense/BM25 trace scores, confidence gate & hot-reload
│   ├── ticketing/
│   │   ├── __init__.py
│   │   ├── models.py                   # Pydantic ticket schemas & enums
│   │   ├── sqlite_backend.py           # Local SQLite DB + host-aware ticket URLs + 3 seeded tickets (IT-2847, HR-1088, HR-1092)
│   │   ├── github_backend.py           # GitHub Issues REST API v3 adapter (502 retries + embedded JSON metadata)
│   │   └── service.py                  # Resilient dual-backend TicketingService facade
│   └── agent/
│       ├── __init__.py
│       ├── config.py                   # Dynamic LLM Provider & Model registry + FinOps pricing table
│       ├── prompts.py                  # Enterprise persona, zero-hallucination, HITL & off-topic refusal boundary
│       ├── tools.py                    # 5 Google ADK tools with ToolContext state & HITL guardrail
│       └── agent.py                    # SmartDeskAgent (ADK + LiteLLM hot-swap + secondary failover + FinOps + security)
└── tests/
    ├── eval_retrieval.py               # 118-query quantitative Hybrid RAG retrieval benchmark
    ├── eval_generation.py              # 16-query LLM-as-a-Judge Faithfulness & Relevancy benchmark
    ├── test_access_control.py          # 6 portable access gate, whitelist, session budget & headless lock/unlock tests
    ├── test_ticketing.py               # 10 ticketing CRUD, GitHub failover, 502 retry, comments & host-aware URL tests
    ├── test_agent.py                   # 15 tool/HITL/secondary-failover/cost-math/off-topic/live multi-turn tests
    ├── test_rbac_and_privacy.py        # 11 pre-retrieval RBAC zero-leak, ticket ownership, 3-zone gate & editable HITL tests
    ├── test_e2e_integration.py         # 6 offline failover, observability, live re-index, feedback & cross-flow tests
    ├── test_faq_analytics.py           # 2 dynamic 30-day Trending FAQs dedup & rolling window tests
    ├── test_security.py                # 18 YAML-backed prompt injection, jailbreak, SQL/XSS & hot-reload security tests
    └── test_ui.py                      # 2 headless Streamlit AppTest UI verification tests
```

---

## Quickstart & Setup

### 1. Prerequisites
- Python 3.12+
- Git

### 2. Clone and Setup Environment
```bash
git clone https://github.com/Rohit-Saini-Sfdc/smartdesk-ai.git
cd smartdesk-ai

# Create virtual environment
python3.12 -m venv .venv
source .venv/bin/activate  # On Windows: .venv\Scripts\activate

# Install dependencies
pip install --upgrade pip
pip install -r requirements.txt
```

### 3. Configure Environment Variables
Create a `.env` file in the project root:
```bash
# OpenAI Configuration (Required for GPT-4o & text-embedding-3-small)
OPENAI_API_KEY=your_openai_api_key_here

# LangSmith Observability (Optional)
LANGSMITH_TRACING=true
LANGSMITH_API_KEY=your_langsmith_key_here
LANGSMITH_PROJECT=smartdesk-ai

# GitHub Issues Ticketing (Optional — automatically falls back to local SQLite if omitted)
GITHUB_TOKEN=your_github_personal_access_token
GITHUB_REPO_OWNER=your_github_username
GITHUB_REPO_NAME=your_repo_name

# Portable Access Control & Session FinOps Caps (Optional — leave blank for open local dev)
APP_ACCESS_CODE=your_access_passcode
ALLOWED_EMAILS=alice@novatech.com,bob@novatech.com
MAX_SESSION_COST_USD=0.50
MAX_SESSION_QUERIES=20
```
*(Note: Ticketing operates out of the box with zero configuration via local SQLite pre-seeded with `IT-2847`, `HR-1088`, and `HR-1092`).*

### 4. Build Indexes & Launch the Web App
```bash
# Build ChromaDB vector store and BM25 index (only needed once or after KB edits)
.venv/bin/python src/rag/indexer.py

# Launch the Streamlit Multi-Tab Application at http://localhost:8501
.venv/bin/streamlit run app.py
```

### 5. Run Automated Tests & Benchmarks
```bash
# Run full 70-test automated suite (RBAC + Privacy + Access Control + Ticketing + ADK Agent + E2E + Security + FAQ + UI)
.venv/bin/pytest -v

# Run 118-query Hybrid RAG quantitative retrieval benchmark
.venv/bin/python tests/eval_retrieval.py

# Run 16-query LLM-as-a-Judge Generation Evaluation (Faithfulness & Answer Relevancy)
.venv/bin/python tests/eval_generation.py
```

### 6. Sample Conversation Flows

#### Flow A — Grounded Policy Resolution (Hybrid RAG + Citation)
> **Employee:** *How many days of annual PTO do NovaTech employees get per year, and how many can carry over?*  
> **SmartDesk AI:** Full-time NovaTech employees receive **18 days of annual Paid Time Off (PTO)** per calendar year (accrued monthly at 1.5 days/month). Up to **5 unused PTO days** may be carried over into the next calendar year, and carried-over days must be used by March 31.  
> `[Source: HR-01 — Annual Paid Time Off (PTO) Policy]`

#### Flow B — Knowledge Gap Escalation + Human-in-the-Loop (HITL) Confirmation
> **Employee:** *My laptop screen has been flickering nonstop since this morning and I can't work. My email is dev.ops@novatech.com.*  
> **SmartDesk AI:** I'm sorry to hear about your display issue. Hardware malfunctions require hands-on IT Desktop Support rather than policy self-service. Here is the support ticket I will create for you:
> - **Employee Email:** `dev.ops@novatech.com`
> - **Title:** Laptop Display Constantly Flickering
> - **Category:** IT Support | **Priority:** High
> - **Description:** Employee reports nonstop flickering on laptop screen since morning despite restarting twice, blocking work.
>
> *Shall I go ahead and submit this support ticket?* *(Also displays interactive **Confirm & Submit / Cancel** buttons in Tab 1)*  
> **Employee:** *Yes, please go ahead.*  
> **SmartDesk AI:** Your support ticket **IT-3004** has been created (`Open`). Priority SLA: target first response within **2 business hours**.

#### Flow C — Real-Time Multi-Ticket Status Tracking (Session Memory)
> **Employee:** *Can you check the status of my open tickets? My email is jane.doe@novatech.com.*  
> **SmartDesk AI:** I found **2 tickets** linked to `jane.doe@novatech.com`:
> 1. **`IT-2847` — Monitor Flickering Issue** (`In Progress` · High) — *Latest IT update (Marcus Vance): "Replacement 4K Dell UltraSharp monitor ordered from depot, scheduled delivery by Thursday."*
> 2. **`HR-1088` — Client Dinner Receipt Clarification** (`Open` · Low) — *Latest Expense Ops update (Priya Nair): "Assigned to Expense Ops queue; please attach the itemized restaurant receipt in Concur."*
>
> Would you like to add a follow-up note to either ticket?

---

### 7. Target Cloud Deployment (Vertex AI Agent Engine + Cloud Run)
When ready to deploy to Google Cloud (GCP):
```bash
# 1. Deploy Google ADK Agent to Vertex AI Agent Engine (with native GCP Cloud Trace & Logging)
export GOOGLE_CLOUD_PROJECT="your-gcp-project-id"
export GOOGLE_CLOUD_LOCATION="us-central1"
export GOOGLE_CLOUD_STAGING_BUCKET="gs://your-staging-bucket"
python deploy/deploy_vertex_agent.py

# 2. Deploy Streamlit Frontend to Google Cloud Run (using Google Secret Manager)
export VERTEX_AGENT_RESOURCE_NAME="projects/.../locations/.../reasoningEngines/..."
./deploy/deploy_cloud_run.sh
```
Local container testing is also available via `docker compose up --build`.

---

## Architecture & Design Decisions Summary
Full chronological logs and architectural rationale (**AD-01** through **AD-22**) are documented in [`documents/journey.md`](documents/journey.md) and presented visually in [`documents/overview.md`](documents/overview.md). Highlights:
- **Dual-Chunking & Parent Document Retrieval (AD-07):** Indexes both `policy_body` and synthetic `faq_keywords` chunks to overcome query-document asymmetry while always passing 100% of the complete parent policy to the LLM.
- **Resilient Dual-Backend Ticketing (AD-08 & AD-13):** Embeds lossless JSON metadata (`<!-- smartdesk_meta: {...} -->`) in GitHub Issues (shared persistent store across cloud tiers with 502 retry recovery) with host-aware SQLite failover.
- **Two-Stage Programmatic HITL Guardrail (AD-09):** Combines `draft_support_ticket` + `create_support_ticket(user_confirmed=True)` backed by Google ADK `ToolContext.state`, powering both conversational confirmation and interactive Streamlit Approve/Cancel cards.
- **Enterprise Split Cloud Architecture & Native GCP Observability (AD-11):** Separates Vertex AI Agent Engine (managed ADK runtime) from Cloud Run (Streamlit UI) with OpenTelemetry → GCP Cloud Trace, structured JSON Cloud Logging, and live LangSmith tracing.
- **Eval-Driven Confidence Gate Calibration (AD-12):** Step 6 LLM-as-a-Judge auditing identified and resolved paraphrased-query false escalations using parent-doc overlap + ChromaDB cosine similarity, achieving `1.000` Faithfulness and `1.000` Answer Relevancy.
- **Zero-Downtime Admin Operations (AD-14, AD-15, AD-16):** Live incremental policy re-chunking/re-indexing (`upsert_document()` + `reload_indexes()`), Admin LLM Provider/Model hot-swap (`🌐 App-Wide` vs `👤 Session`) via LiteLLM, and closed-loop 👍/👎 human feedback with CSV/JSON regression eval export.
- **Security, FinOps, Dynamic FAQs & Cloud Access Control (AD-17..AD-21):** `< 1 ms` pre-validation input security guardrail (`src/security.py`), live per-query token/USD cost tracking + automatic secondary LLM failover, PII-safe 30-day Trending FAQs (`src/faq_analytics.py`), Streamlit Community Cloud readiness (`st.secrets` sync + cold-boot auto-indexing), and portable secret-backed access control + session FinOps caps (`src/access_control.py`).

---

## License
MIT License.
