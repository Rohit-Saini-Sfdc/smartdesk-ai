# SmartDesk AI — Intelligent IT & HR Operations Agent

**Live App:** https://smartdesk-ai-novatech.streamlit.app/ *(Streamlit Community Cloud + live GitHub Issues ticketing)*

**SmartDesk AI** is an enterprise conversational operations agent designed as a first-line support tier for employee IT and HR services. Built for *NovaTech Solutions* (a fictional 500-employee enterprise SaaS), SmartDesk AI resolves repetitive questions from a curated knowledge base, autonomously escalates unresolvable queries by opening support tickets, and enables employees to track ticket status in real-time.

---

## Key Features

1. **Hybrid Retrieval-Augmented Generation (Hybrid RAG)**:
   - Combines dense semantic vector search (**ChromaDB** with OpenAI `text-embedding-3-small`) and sparse lexical search (**BM25** with custom suffix stemming).
   - Merges results using **Reciprocal Rank Fusion (RRF)** ($k=60$) to balance conceptual meaning with exact keyword matching (e.g., product names, forms, policy numbers).
   - Strict source attribution citations with zero hallucination.

2. **Confidence Gating & Autonomous Escalation**:
   - Calculates a normalized confidence score $[0.0, 1.0]$.
   - Detects when queries fall below confidence thresholds or match engineered out-of-scope gaps (e.g., physical hardware defects, parking permits, production database access).
   - Automatically transitions to the **Ticket Creation Flow** instead of fabricating answers.

3. **Human-in-the-Loop (HITL) Ticket Creation**:
   - Gathers mandatory fields: Employee Email, Issue Title, Description, Category (`IT Support` or `HR Policies`), and Priority.
   - Presents an interactive preview summary for explicit employee approval before executing write operations.
   - Integrates with external ticketing systems (**GitHub Issues REST API**) with an automatic **SQLite local fallback** for offline environments.

4. **Real-Time Ticket Status Tracking**:
   - Queries tickets associated with the employee's email.
   - Handles single or multiple tickets with interactive selection, displaying current status (`Open`, `In Progress`, `Resolved`, `Closed`) and technician comments.

5. **Enterprise Security, FinOps & Multi-Platform Observability**:
   - **Pre-Validation Input Security Guardrail** (`src/security.py`, `< 1 ms`, 0 LLM calls) + strict IT/HR domain-scope off-topic deflection.
   - **Portable Secret-Backed Access Control & Session FinOps Caps** (`src/access_control.py`: `APP_ACCESS_CODE`, `ALLOWED_EMAILS`, `MAX_SESSION_COST_USD`, `MAX_SESSION_QUERIES`).
   - **FinOps Transparency & LLM Resilience**: Live per-query & cumulative session token/USD cost tracking + automatic secondary LLM failover (`LiteLLM`).
   - **Dynamic Trending FAQs (30d) & Closed-Loop 👍/👎 Feedback**: PII-safe policy-grouped trending prompts + admin triage & regression eval export.
   - **Unified Observability**: Native OpenTelemetry → **GCP Cloud Trace**, structured JSON Cloud Logging, and **LangSmith** (`@traceable`).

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
| **Step 1** | Knowledge Base & Escalation Gaps | ✅ Complete | 50 policies across 4 domains + 6 deliberate escalation gaps |
| **Step 2** | Hybrid RAG Pipeline & Retrieval Eval | ✅ Complete | **99.0%** Hit@1 · **100.0%** Hit@3 · **0.995** MRR · **100.0%** Gap Recall (118 queries) |
| **Step 3** | Dual-Backend Ticketing Adapter | ✅ Complete | GitHub Issues REST API (502 retry + live cloud persistence) + host-aware SQLite failover · **9/9** tests passing |
| **Step 4** | Google ADK Multi-Tool Agent | ✅ Complete | Provider-agnostic LiteLLM · 5 tools + HITL/security/off-topic guardrails + secondary LLM failover + FinOps cost · **15/15** tests passing |
| **Step 5** | Streamlit Multi-Tab Web App | ✅ Complete | Chat + HITL + 👍/👎 Feedback + 30d Trending FAQs, Ticket Dashboard (`?tab=tickets`), Admin LLM Hot-Swap & Live KB Re-Index, Portable Access Gate · **8/8** UI & access tests |
| **Step 6** | End-to-End Generation Eval & Suite | ✅ Complete | **1.000** Faithfulness · **1.000** Relevancy · **100.0%** Zero-Hallucination · **56/56** pytest passing |
| **Step 7** | Cloud Deployment & Security | ✅ Live on Streamlit Cloud | Live at [smartdesk-ai-novatech.streamlit.app](https://smartdesk-ai-novatech.streamlit.app/) (GitHub Issues + LangSmith + Access Gate) + GCP Vertex AI Agent Engine & Cloud Run scripts ready |

---

## Project Structure

```text
smartdesk-ai/
├── app.py                              # Multi-tab Streamlit web app (Chat, HITL, 👍/👎 Feedback, Admin LLM & Live Re-Index)
├── Dockerfile                          # Production container image for Cloud Run & local Docker
├── docker-compose.yml                  # Local Docker Compose orchestration
├── .env.example                        # Environment template (LLM Providers, GitHub, GCP, LangSmith)
├── README.md                           # Project overview, benchmarks, quickstart & GCP runbook
├── OVERVIEW.md                         # Executive & Technical Demo Guide (11 Mermaid diagrams + 9 live demos)
├── Guiding principals/
│   └── GUIDING_PRINCIPLES.md           # 7 Core Engineering Principles (Abstraction, OTel, Cost, Resilience, Security, Testing)
├── REQUIREMENTS.md                     # Product Requirements Document (PRD)
├── journey.md                          # Chronological progress & Architecture Decisions (AD-01..AD-21)
├── requirements.txt                    # Project dependencies
├── pytest.ini                          # Pytest path & discovery configuration
├── .streamlit/
│   └── config.toml                     # Enterprise light-slate UI theme
├── deploy/
│   ├── vertex_agent_app.py             # Vertex AI Agent Engine AdkApp wrapper (GCP Cloud Trace enabled)
│   ├── deploy_vertex_agent.py          # Vertex AI Agent Engine deployment script (Secret Manager wired)
│   └── deploy_cloud_run.sh             # Google Cloud Run Streamlit deployment script (Secret Manager wired)
├── scripts/
│   └── generate_kb.py                  # Compiles domain Markdown docs from canonical JSON
├── data/
│   ├── retrieval_eval_report.json      # Step 2 quantitative retrieval benchmark (118 queries)
│   ├── generation_eval_report.json     # Step 6 LLM-as-a-Judge generation scorecard (16 queries)
│   └── knowledge_base/
│       ├── kb_entries.json             # Canonical master dataset (50 policies)
│       ├── deliberate_gaps.json        # 6 intentional escalation test scenarios
│       └── markdown/                   # 50 generated Markdown policy docs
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
    ├── test_ticketing.py               # 9 ticketing CRUD, GitHub failover, 502 retry & host-aware URL tests
    ├── test_agent.py                   # 15 tool/HITL/secondary-failover/cost-math/off-topic/live multi-turn tests
    ├── test_e2e_integration.py         # 6 offline failover, observability, live re-index, feedback & cross-flow tests
    ├── test_faq_analytics.py           # 2 dynamic 30-day Trending FAQs dedup & rolling window tests
    ├── test_security.py                # 16 prompt injection, jailbreak, SQL/XSS & zero-LLM-call security tests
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
# Run full 56-test automated suite (Access Control + Ticketing + Google ADK Agent + E2E + Security + FAQ + UI)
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
Full chronological logs and architectural rationale (**AD-01** through **AD-21**) are documented in [`journey.md`](journey.md) and presented visually in [`OVERVIEW.md`](OVERVIEW.md). Highlights:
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
