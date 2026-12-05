# SmartDesk AI — Intelligent IT & HR Operations Agent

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

5. **Production-Ready Observability**:
   - Integrated with **LangSmith** for trace visualization, token consumption tracking, and latency monitoring.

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
| **Step 3** | Dual-Backend Ticketing Adapter | ✅ Complete | GitHub Issues REST API + SQLite failover · **7/7** tests passing |
| **Step 4** | Google ADK Multi-Tool Agent | ✅ Complete | GPT-4o via LiteLLM · 5 tools + programmatic HITL guardrail · **9/9** unit & live tests passing |
| **Step 5** | Streamlit Multi-Tab Web App | ✅ Complete | Chat + HITL card, Ticket Tracker, Hybrid RAG Sandbox · **2/2** AppTest UI tests passing |
| **Step 6** | End-to-End Generation Eval & Suite | ⏳ Next | LLM-as-a-Judge Faithfulness & Answer Relevancy + LangSmith trace audit |
| **Step 7** | Docker Containerization & Final Docs | ⏳ Planned | `Dockerfile`, `docker-compose.yml`, final deployment guide |

---

## Project Structure

```text
smartdesk-ai/
├── app.py                              # Multi-tab Streamlit web application
├── README.md                           # Project overview, benchmarks & quickstart
├── REQUIREMENTS.md                     # Product Requirements Document (PRD)
├── journey.md                          # Chronological progress & Architecture Decisions (AD-01..AD-10)
├── requirements.txt                    # Project dependencies
├── pytest.ini                          # Pytest path & discovery configuration
├── .gitignore                          # Git ignore rules (.venv, .env, chroma_db, *.db)
├── .streamlit/
│   └── config.toml                     # Enterprise light-slate UI theme
├── scripts/
│   └── generate_kb.py                  # Compiles domain Markdown docs from canonical JSON
├── data/
│   ├── retrieval_eval_report.json      # Step 2 quantitative retrieval benchmark artifact
│   └── knowledge_base/
│       ├── kb_entries.json             # Canonical master dataset (50 policies)
│       ├── deliberate_gaps.json        # 6 intentional escalation test scenarios
│       └── markdown/                   # 50 generated Markdown policy docs
│           ├── it_support/             # 15 IT policies
│           ├── hr_policies/            # 15 HR policies
│           ├── onboarding/             # 10 Onboarding guides
│           └── payroll_and_compensation/ # 10 Payroll & Comp policies
├── src/
│   ├── __init__.py
│   ├── rag/
│   │   ├── __init__.py
│   │   ├── indexer.py                  # Dual-chunking (policy_body + faq_keywords), ChromaDB & BM25
│   │   └── hybrid_retriever.py         # Dual search, RRF fusion, confidence gate & parent doc resolution
│   ├── ticketing/
│   │   ├── __init__.py
│   │   ├── models.py                   # Pydantic ticket schemas & enums
│   │   ├── sqlite_backend.py           # Local SQLite database + seeded sample tickets (IT-2847, HR-1092)
│   │   ├── github_backend.py           # GitHub Issues REST API v3 adapter with embedded JSON metadata
│   │   └── service.py                  # Resilient dual-backend TicketingService facade
│   └── agent/
│       ├── __init__.py
│       ├── prompts.py                  # Enterprise persona, zero-hallucination & HITL instructions, SLAs
│       ├── tools.py                    # 5 Google ADK tools with ToolContext state & HITL guardrail
│       └── agent.py                    # SmartDeskAgent (Google ADK + LiteLLM GPT-4o + LangSmith hook)
└── tests/
    ├── eval_retrieval.py               # 118-query quantitative Hybrid RAG retrieval benchmark
    ├── test_ticketing.py               # 7 ticketing unit & GitHub failover tests
    ├── test_agent.py                   # 6 tool/HITL unit tests + 3 live multi-turn GPT-4o flows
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
```
*(Note: Ticketing operates out of the box with zero configuration via local SQLite pre-seeded with `IT-2847` and `HR-1092`).*

### 4. Build Indexes & Launch the Web App
```bash
# Build ChromaDB vector store and BM25 index (only needed once or after KB edits)
.venv/bin/python src/rag/indexer.py

# Launch the Streamlit Multi-Tab Application at http://localhost:8501
.venv/bin/streamlit run app.py
```

### 5. Run Automated Tests & Benchmarks
```bash
# Run full automated test suite (Ticketing + Google ADK Agent + Streamlit UI)
.venv/bin/pytest -v

# Run 118-query Hybrid RAG quantitative retrieval benchmark
.venv/bin/python tests/eval_retrieval.py
```

---

## Architecture & Design Decisions Summary
Full chronological logs and architectural rationale (**AD-01** through **AD-10**) are documented in [`journey.md`](journey.md). Highlights:
- **Dual-Chunking & Parent Document Retrieval (AD-07)**: Indexes both `policy_body` and synthetic `faq_keywords` chunks to overcome query-document asymmetry while always passing 100% of the complete parent policy to the LLM.
- **Resilient Dual-Backend Ticketing (AD-08)**: Embeds lossless JSON metadata (`<!-- smartdesk_meta: {...} -->`) in GitHub Issues and fails over seamlessly to local SQLite on any network or auth error.
- **Two-Stage Programmatic HITL Guardrail (AD-09)**: Combines `draft_support_ticket` + `create_support_ticket(user_confirmed=True)` backed by Google ADK `ToolContext.state`, powering both conversational confirmation and interactive Streamlit Approve/Cancel cards.

---

## License
MIT License.
