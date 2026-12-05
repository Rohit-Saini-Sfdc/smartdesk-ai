# SmartDesk AI — Functional & Technical Overview

**Audience:** Engineering Leadership, Product Stakeholders, Platform & Cloud Infrastructure Teams  
**System:** SmartDesk AI — Enterprise IT & HR Operations Conversational Agent  
**Target Organization:** NovaTech Solutions (500-Employee Enterprise SaaS)  
**Architecture Pattern:** Hybrid RAG + Google ADK Multi-Tool Agent + Human-in-the-Loop (HITL) Ticketing  
**Deployment Target:** Local Development Verified · Enterprise Split on Google Cloud (**Vertex AI Agent Engine + Cloud Run**)

---

# Part 1: Functional Overview

## 1. What We Are Building

Enterprise IT and People Operations (HR) teams spend a disproportionate share of daily capacity answering repetitive employee questions—password resets, VPN troubleshooting, PTO balances, expense caps, onboarding checklists, and payroll schedules—while still having to triage urgent hardware failures and access escalations. Policies exist across internal wikis, yet employees frequently struggle to find authoritative answers quickly, driving up ticket volume and slowing resolution times.

**SmartDesk AI** serves as an intelligent, conversational **Tier-1 IT & HR Operations Agent** positioned between employees and corporate operations teams. It delivers three tightly integrated operational capabilities inside a single multi-tab web application:

1. **Instant Self-Service Policy Resolution (Grounded Hybrid RAG)**
   - Answers factual and procedural questions in seconds across **50 curated enterprise policies** spanning four domains:
     - **IT Support (15 policies):** Self-service password reset, GlobalProtect VPN, Duo MFA, software catalog (Figma/JetBrains), MDM, 36-month laptop refresh, phishing response, Follow-Me printing, \$750 WFH equipment stipends.
     - **HR Policies (15 policies):** Annual PTO (18 days/yr, 5-day carryover), sick leave (10 days, doctor's note at 3+ consecutive days), casual & parental leave, hybrid WFH core hours (10 AM–4 PM), SAP Concur expenses (\$85/day meal cap), anti-harassment (POSH), \$2,500 referral bonuses.
     - **Onboarding (10 policies):** Day-1 schedule, laptop delivery timeline, Form I-9 (3-day deadline), buddy program, 14-day compliance training, 30-day insurance enrollment window, 90-day probation.
     - **Payroll & Compensation (10 policies):** Semi-monthly paydays, W-2 / tax declarations, 5% 401(k) company match, annual bonuses, 4-year RSU vesting (1-year cliff), PagerDuty on-call pay, \$315 transit benefits.
   - Quotes exact numbers, deadlines, and URLs with verifiable source citations (`[Source: HR-01 — Annual Paid Time Off]`).

2. **Autonomous Escalation & Human-in-the-Loop (HITL) Ticket Creation**
   - Enforces strict **zero-hallucination boundaries**. When an inquiry falls outside documented policy—including **6 engineered escalation scenarios** (physical hardware damage, basement/EV parking permits, extended unpaid sabbaticals, visa/immigration sponsorship, production AWS/DB root access, lost physical security badges)—SmartDesk AI refuses to guess.
   - Instead, it empathetically acknowledges the gap, collects required ticket context (remembering the employee's corporate email across turns), presents a structured preview card, and **requires explicit human confirmation** before submitting the support ticket.

3. **Real-Time Ticket Status Tracking & Follow-Up Notes**
   - Enables employees to check live status (`Open`, `In Progress`, `Resolved`, `Closed`), priority, SLA guidance, and technician updates across their tickets—or append follow-up notes directly from chat or the dashboard.

### User Experience (3-Tab Web Application)
- **Tab 1 — SmartDesk AI Assistant:** Multi-turn chat interface with verified citation pills, expandable tool-call trace inspection, and an interactive **HITL Ticket Confirmation Card** (`Confirm & Submit` / `Cancel Draft`).
- **Tab 2 — Ticket Management Dashboard:** Live KPI bar, filterable ticket directory (by Ticket ID, email, title, status, priority), full technician comment history, and inline comment posting.
- **Tab 3 — Knowledge Base & Observability Explorer:** Verified Retrieval & Generation Quality Scorecards, a **Live Hybrid Search & Confidence Gate Sandbox**, a searchable 50-policy directory, and deliberate gap documentation.

### Verified Quality & Safety Benchmarks

| Evaluation Dimension | Benchmark Suite | Verified Result |
| :--- | :--- | :--- |
| **Top-1 Retrieval Accuracy (Hit@1)** | 118-query Hybrid RAG benchmark | **99.0%** (99/100 in-scope) |
| **Top-3 Retrieval Accuracy (Hit@3)** | 118-query Hybrid RAG benchmark | **100.0%** (100/100 in-scope) |
| **Mean Reciprocal Rank (MRR)** | 118-query Hybrid RAG benchmark | **0.995** |
| **Gap Escalation Recall** | 18 deliberate gap queries | **100.0%** (18/18 caught) |
| **Generation Faithfulness (Grounding)** | 16-query LLM-as-a-Judge audit | **1.000** (100%) |
| **Answer Relevancy** | 16-query LLM-as-a-Judge audit | **1.000** (100%) |
| **Citation & Zero-Hallucination Rate** | 16-query LLM-as-a-Judge audit | **100.0%** |
| **HITL Restraint (Zero Silent Tickets)** | Automated + Live GPT-4o tests | **100.0%** (22/22 pytest passing) |

---

## 2. High-Level Flow of Use Cases & How It Works

```mermaid
flowchart LR
    Emp(["Employee Message"]) --> Agent["SmartDesk AI Orchestrator"]
    Agent --> Intent{"Classify Intent"}

    Intent -->|"Policy / IT / HR Question"| FlowA["Flow A: Hybrid RAG Search"]
    FlowA --> Gate{"Confidence >= 0.38 AND Not a Gap?"}
    Gate -->|"Yes (Authoritative Match)"| Ans["Grounded Answer + Source Citations"]
    Gate -->|"No (Knowledge Gap)"| FlowB

    Intent -->|"Escalation / New Issue"| FlowB["Flow B: Gather Context & Draft Ticket"]
    FlowB --> Preview["Present HITL Confirmation Preview Card"]
    Preview --> Approve{"Employee Approves?"}
    Approve -->|"Yes"| Create["Submit Ticket -> Return ID, URL & SLA"]
    Approve -->|"Edit / Cancel"| Revise["Revise Draft or Cancel Safely"]

    Intent -->|"Check Ticket Status"| FlowC["Flow C: Lookup by Ticket ID or Session Email"]
    FlowC --> TicketRes{"Tickets Found?"}
    TicketRes -->|"1 Ticket"| Detail["Show Status, Priority & Technician Notes"]
    TicketRes -->|"Multiple"| Multi["List Summary & Offer Drill-Down"]
    TicketRes -->|"None"| Offer["Inform & Offer to Open New Ticket"]
```

### Walkthrough of Core Operational Flows

- **Use Case 1 — Policy Self-Service (Flow A):**
  1. Employee asks: *"How many days of annual PTO do we get and how many can carry over?"*
  2. Agent invokes `search_knowledge_base`, fusing semantic embeddings and BM25 keywords via Reciprocal Rank Fusion (RRF), and resolves the full parent document (`HR-01`).
  3. Confidence clears the threshold (`>= 0.38`); agent responds with exact figures (**18 days/year**, **5-day carryover cap**) and renders a verified `[Source: HR-01]` citation pill.

- **Use Case 2 — Knowledge Gap → HITL Ticket Creation (Flow B):**
  1. Employee reports: *"My laptop screen has been flickering nonstop since this morning and I can't work."*
  2. Hybrid RAG detects an engineered hardware gap (`escalation_needed = True`) and instructs the agent not to fabricate policy rules.
  3. Agent asks for any missing mandatory details (reusing corporate email from session memory if already shared) and invokes `draft_support_ticket`, storing `pending_ticket_draft` in session state.
  4. Both the chat message and an interactive **HITL Confirmation Card** display Title, Category, Priority, Description, and SLA guidance.
  5. Only after explicit approval (clicking **Confirm & Submit** or replying *"Yes, go ahead"*) does `create_support_ticket(user_confirmed=True)` persist the ticket and return the reference ID (e.g., `IT-3003` or `GH-42`), direct tracking URL, and SLA response target.

- **Use Case 3 — Live Ticket Status Tracking & Follow-Up (Flow C):**
  1. Employee asks: *"What is the status of my open tickets?"*
  2. Agent recalls `employee_email` from session memory (or prompts once if unknown) and calls `check_ticket_status`.
  3. Returns live ticket details (e.g., `IT-2847` — `In Progress` — *"Replacement 4K Dell UltraSharp monitor ordered, scheduled delivery by Thursday"*). If the employee adds a follow-up note, `add_ticket_comment` appends it in real time.

---

# Part 2: Technical Overview

## 3. Technology Stack & Engineering Choices

| Capability | Technology | Version / Specification | Architectural Role |
| :--- | :--- | :--- | :--- |
| **Language & Runtime** | Python | 3.12+ | Core backend, RAG pipeline, agent orchestration, and UI |
| **Agent Orchestration** | **Google ADK** (`google-adk`) | v2.15.1 | Code-first `LlmAgent`, `Runner`, typed tool schemas, `ToolContext`, and session state management |
| **Foundation LLM** | **OpenAI GPT-4o** via **LiteLLM** | `LiteLlm(model="openai/gpt-4o")` | Multi-turn reasoning, tool selection, grounded synthesis, and LLM-as-a-Judge auditing |
| **Dense Embeddings** | **OpenAI** | `text-embedding-3-small` (1,536-dim) | Semantic retrieval across paraphrased employee inquiries |
| **Vector Store** | **ChromaDB** | Local persistent HNSW + SQLite | Sub-millisecond ANN semantic vector search with metadata filtering |
| **Sparse Keyword Engine** | **BM25Okapi** (`rank-bm25`) | Custom suffix stemmer + pickle index | Exact lexical matching for acronyms, tool names, and policy codes (`GlobalProtect`, `W-2`, `401(k)`) |
| **Data Validation** | **Pydantic v2** | Strongly-typed schemas & Enums | Enforces strict ticket request/response contracts across tools and backends |
| **Web Presentation** | **Streamlit** | v1.67.0 | Multi-tab interactive web app with `@st.cache_resource` singletons and headless `AppTest` testing |
| **Ticketing Integration** | **GitHub Issues REST API v3** + **SQLite** | Resilient Facade Adapter | Cloud ticketing with automatic zero-downtime local SQLite failover |
| **Observability** | **OpenTelemetry → GCP Cloud Trace**, **Cloud Logging**, **LangSmith** | Dual-provider instrumentation | Native Google ADK OTel spans, structured JSON turn logs, and chain-level LLM tracing |
| **Testing & Eval** | **Pytest**, **Streamlit AppTest**, **Custom Eval Harnesses** | 22 automated tests + 134 eval queries | Unit, live multi-turn, failover, UI, retrieval (Hit@K/MRR), and generation (Faithfulness/Relevancy) |

### Why This Tech Stack? (Key Decisions & Strategic Benefits)

Each technology choice was evaluated against enterprise requirements for **accuracy, zero-hallucination safety, vendor portability, fast iteration, and cloud readiness**:

| Technical Decision | Alternatives Considered | Why We Chose It & Key Benefits |
| :--- | :--- | :--- |
| **Google ADK (`google-adk`)** for Agent Orchestration | Custom `while`-loop tool calling, LangGraph | **Code-first structure with native GCP path:** Provides strongly-typed Python tool registration, automatic `ToolContext` state injection (hidden from LLM schemas), native OpenTelemetry span emission, and zero-rewrite deployment onto **Vertex AI Agent Engine**. |
| **OpenAI GPT-4o via LiteLLM** | Direct OpenAI SDK or single-vendor lock-in | **Model quality + vendor portability:** GPT-4o delivers high tool-calling reliability and strict instruction adherence (100% faithfulness/relevancy verified), while `LiteLlm` decouples the agent from any single model provider—allowing one-line switching to Gemini, Claude, or self-hosted endpoints via `SMARTDESK_LLM_MODEL`. |
| **Hybrid Search (ChromaDB + BM25Okapi + RRF)** + **Dual-Chunking & Parent Doc Resolution** | Pure dense vector search, hosted Pinecone/Weaviate | **Eliminates blind spots of single-mode search:** Pure vector search often misses exact acronyms/product codes (`W-2`, `401(k)`, `GlobalProtect`), while pure keyword search misses paraphrased intent (*"take a day off"* → *Casual Leave*). Fusing both via RRF ($k=60$) with synthetic `faq_keywords` anchors and full parent-document resolution achieved **99.0% Hit@1**, **100.0% Hit@3**, and **0.995 MRR** with zero managed vector DB cost. |
| **OpenAI `text-embedding-3-small`** | Local Sentence-Transformers, `text-embedding-3-large` | **Optimal cost-to-accuracy ratio:** Delivers strong semantic separation across paraphrased HR/IT queries at negligible API cost (< \$0.001 per 100+ queries) and low latency (~210 ms end-to-end retrieval), without bundling multi-gigabyte PyTorch model weights into the container image. |
| **Dual-Backend Ticketing (`GitHub Issues` + `SQLite` Facade)** | Jira, ServiceNow, Zendesk directly | **Real-world API fidelity + zero-downtime resilience:** GitHub Issues provides a free, production REST API with labels, URLs, and technician comments (carrying lossless corporate metadata via embedded HTML JSON comments), while the automatic SQLite failover guarantees offline execution and prevents outages if external APIs time out or hit rate limits. Swapping in Jira/ServiceNow later only requires adding one adapter behind `TicketingService`. |
| **Streamlit Multi-Tab Web App** | Custom React/Next.js + FastAPI backend | **Rapid enterprise delivery & unified Python codebase:** Delivers interactive chat, live HITL confirmation cards, ticket dashboards, and RAG observability sandboxes in pure Python—eliminating frontend/backend serialization overhead while supporting headless CI regression testing (`streamlit.testing.v1.AppTest`) and native WebSockets on Cloud Run. |
| **Vertex AI Agent Engine + Cloud Run (Enterprise Split)** | Single monolithic VM / GKE cluster | **Managed scaling & clean separation of concerns:** Offloads agent session persistence, IAM governance, and LLM scaling to Vertex AI Agent Engine while keeping the Streamlit UI stateless and scale-to-zero on Cloud Run—minimizing operational overhead and idle cost. |
| **Dual Observability (GCP Cloud Trace / Logging + Optional LangSmith)** | Vendor-locked SaaS tracing only | **Enterprise governance + developer ergonomics:** Native Google ADK OpenTelemetry spans and structured JSON logs flow directly into GCP Cloud Trace, Cloud Logging, and Cloud Monitoring inside the corporate cloud boundary, while optional LangSmith `@traceable` adds prompt-level replay and evaluation workflows without mandatory third-party data egress. |
| **Python 3.12 + Pydantic v2 + Pytest** | Node.js / TypeScript | **First-class AI ecosystem & strict runtime contracts:** Python 3.12 provides mature pre-built C-wheels for ChromaDB, ADK, and scientific tooling; Pydantic v2 guarantees strict schema validation across LLM tool calls and ticketing APIs; Pytest + LLM-as-a-Judge harnesses provide repeatable, quantitative quality gates. |

---

## 4. Component View (Layered Architecture)

SmartDesk AI is structured into **five clean, decoupled architectural layers** so each concern can be tested, scaled, or swapped independently:

```mermaid
flowchart TD
    subgraph L1 ["Layer 1: Presentation Layer (app.py, .streamlit/config.toml)"]
        P1["Tab 1: AI Chat + HITL Approval Card"]
        P2["Tab 2: Live Ticket Dashboard"]
        P3["Tab 3: KB & Observability Explorer"]
    end

    subgraph L2 ["Layer 2: Orchestration & Agent Layer (src/agent/)"]
        O1["SmartDeskAgent (Google ADK Runner + LiteLlm GPT-4o)"]
        O2["System Prompt & SLA Policies (prompts.py)"]
        O3["5 Typed ADK Tools + ToolContext State (tools.py)"]
    end

    subgraph L3 ["Layer 3: Knowledge & Hybrid Retrieval Layer (src/rag/)"]
        R1["KnowledgeBaseIndexer (Dual-Chunking)"]
        R2["HybridRetriever (ChromaDB + BM25 + RRF k=60)"]
        R3["Calibrated Confidence Gate & Parent Doc Store"]
    end

    subgraph L4 ["Layer 4: Integration & Persistence Layer (src/ticketing/)"]
        I1["TicketingService Resilient Facade (service.py)"]
        I2["GitHubBackend (REST API v3 + Embedded Metadata)"]
        I3["SQLiteBackend (Local Relational DB + Failover)"]
    end

    subgraph L5 ["Layer 5: Observability, Evaluation & Deployment (src/observability.py, tests/, deploy/)"]
        X1["GCP Cloud Trace (OTel) + Cloud Logging + LangSmith"]
        X2["Retrieval (118q) & LLM-as-a-Judge Generation (16q) Evals"]
        X3["Vertex AI Agent Engine + Cloud Run Packaging"]
    end

    L1 --> L2
    L2 --> L3
    L2 --> L4
    L2 -.-> L5
    L3 -.-> L5
    L4 -.-> L5
```

1. **Presentation Layer (`app.py`, `.streamlit/config.toml`)**
   - Renders the 3-tab Streamlit UI, sidebar identity/telemetry controls, citation badges, expandable tool-execution traces, and the interactive HITL approval card.
   - Uses `@st.cache_resource` to share read-heavy singletons (`HybridRetriever`, `TicketingService`) while isolating per-user conversational state in `st.session_state`.
   - Designed for clean split deployment on **Google Cloud Run** (communicating either in-process locally or with a remote **Vertex AI Agent Engine** endpoint via `VERTEX_AGENT_RESOURCE_NAME`).

2. **Orchestration & Agent Layer (`src/agent/`)**
   - **`agent.py` (`SmartDeskAgent`)**: Wraps Google ADK `Agent` (`LlmAgent`), `Runner`, and `InMemorySessionService` (or Vertex AI managed sessions in GCP), emitting structured `SmartDeskResponse` payloads and `EventActions(state_delta=...)` updates.
   - **`prompts.py`**: Defines NovaTech's enterprise persona, zero-hallucination grounding directives, citation format, HITL workflow rules, and priority SLA guidance.
   - **`tools.py` (`SmartDeskTools`)**: Dependency-injected container registering five Google ADK tools (`search_knowledge_base`, `draft_support_ticket`, `create_support_ticket`, `check_ticket_status`, `add_ticket_comment`) with automatic `ToolContext.state` injection (hidden from LLM tool schemas) and a **programmatic Python HITL guardrail** blocking unconfirmed ticket creation (`user_confirmed=False`).

3. **Knowledge & Retrieval Layer (`src/rag/`)**
   - **`indexer.py` (`KnowledgeBaseIndexer`)**: Reads the canonical JSON dataset (`kb_entries.json`) and generates **dual chunks per policy** (100 chunks total across 50 policies):
     - *Chunk 1 (`policy_body`)*: Complete operational rules, thresholds, and steps.
     - *Chunk 2 (`faq_keywords`)*: Synthetic question/synonym/acronym search anchor overcoming query-document asymmetry.
   - **`hybrid_retriever.py` (`HybridRetriever`)**: Runs parallel dense (ChromaDB) + sparse (BM25Okapi) search, merges candidates using **Reciprocal Rank Fusion** ($k=60$, weighted `0.6` dense / `0.4` sparse), applies a calibrated confidence gate (combining normalized RRF, ChromaDB cosine similarity, full parent-document lexical overlap, BM25 score, and boilerplate-filtered deliberate gap detection), and resolves winning matches back to **100% of the unabridged parent policy** (`doc_store`).

4. **Integration & Persistence Layer (`src/ticketing/`)**
   - **`service.py` (`TicketingService`)**: Resilient facade implementing prefix-aware routing (`GH-`/`#` vs `IT-`/`HR-`), cross-backend aggregation, and automatic failover from GitHub Issues to SQLite on any timeout, rate limit, or credential error.
   - **`github_backend.py`**: Integrates with GitHub Issues REST API v3 and embeds lossless JSON metadata (`<!-- smartdesk_meta: {...} -->`) inside issue bodies so corporate email, category, and priority survive round-trips cleanly.
   - **`sqlite_backend.py`**: Local relational database (`tickets` + `comments` tables with indexed email/reference lookups and pre-seeded test records `IT-2847` and `HR-1092`).

5. **Observability, Evaluation & Deployment Layer (`src/observability.py`, `tests/`, `deploy/`)**
   - Centralizes OpenTelemetry export to GCP Cloud Trace, structured JSON turn logging for GCP Cloud Logging, optional LangSmith tracing, quantitative benchmarks, and Vertex AI Agent Engine / Cloud Run packaging.

---

## 5. System Architecture Graph

```mermaid
flowchart TD
    User(["Employee / Operations User"]) <--> UI["Presentation Layer: Streamlit 3-Tab Web App"]

    subgraph CloudRunTier ["Web UI Tier (Local / Google Cloud Run)"]
        UI --> SessionMgr["Session & Interactive HITL Card Controller"]
    end

    subgraph AgentTier ["Orchestration Tier (Local Google ADK / Vertex AI Agent Engine)"]
        SessionMgr <--> ADK["SmartDeskAgent (Google ADK Runner + Session State)"]
        ADK <--> LLM["LiteLlm (OpenAI GPT-4o)"]
        ADK --> T1["search_knowledge_base"]
        ADK --> T2["draft_support_ticket"]
        ADK --> T3["create_support_ticket (HITL Guardrail)"]
        ADK --> T4["check_ticket_status"]
        ADK --> T5["add_ticket_comment"]
    end

    subgraph RAGLayer ["Knowledge & Hybrid Retrieval Layer"]
        T1 --> Dense["ChromaDB Vector Store (text-embedding-3-small)"]
        T1 --> Sparse["BM25Okapi Inverted Index (Suffix Stemmer)"]
        Dense & Sparse --> RRF["Reciprocal Rank Fusion (k=60)"]
        RRF --> ConfGate{"Calibrated Confidence & Gap Gate"}
        ConfGate -->|"Pass"| ParentStore["Parent Document Store (50 Full Policies)"]
        ConfGate -->|"Escalate"| EscSignal["Return Escalation Signal -> Flow B"]
    end

    subgraph IntegrationLayer ["Ticketing Integration & Storage Layer"]
        T2 --> StateDraft[("ADK Session State: pending_ticket_draft")]
        T3 --> Facade["TicketingService Resilient Facade"]
        T4 --> Facade
        T5 --> Facade
        Facade -->|"Primary Cloud API"| GitHub[("GitHub Issues REST API v3")]
        Facade -->|"Default / Automatic Failover"| SQLite[("Local SQLite DB (tickets.db)")]
    end

    subgraph ObsLayer ["Observability & Governance Layer"]
        ADK -.->|"OpenTelemetry Spans"| CloudTrace["GCP Cloud Trace"]
        ADK -.->|"Structured JSON Logs"| CloudLogging["GCP Cloud Logging"]
        ADK -.->|"Optional Chain Traces"| LangSmith["LangSmith"]
    end
```

---

## 6. Runtime Flow (Step-by-Step Intake to Response)

```mermaid
sequenceDiagram
    autonumber
    actor Employee
    participant UI as Streamlit UI (Cloud Run)
    participant Agent as SmartDeskAgent (Google ADK)
    participant LLM as GPT-4o (via LiteLLM)
    participant RAG as HybridRetriever (Chroma + BM25)
    participant Ticket as TicketingService (GitHub / SQLite)
    participant Obs as Observability (OTel / Logging / LangSmith)

    Employee->>UI: Submits message (chat input or quick prompt)
    UI->>Agent: chat(message, session_id, employee_email)
    Agent->>Agent: Ensure ADK session & hydrate state (employee_email, drafts)
    Agent->>LLM: Send system prompt + session history + tool schemas

    alt Flow A: Policy Question
        LLM->>Agent: Tool call: search_knowledge_base(query)
        Agent->>RAG: Parallel Dense (ChromaDB) + Sparse (BM25) -> RRF Fusion
        RAG->>RAG: Apply Confidence Gate & resolve Full Parent Policy
        RAG-->>Agent: Return sources, confidence & parent policy text
        Agent->>Agent: Persist last_retrieval in ToolContext.state
        Agent->>LLM: Tool result -> Synthesize grounded answer with citations
    else Flow B: Knowledge Gap / Ticket Request (2-Turn HITL)
        LLM->>Agent: Tool call: draft_support_ticket(email, title, desc, cat, prio)
        Agent->>Agent: Validate email, normalize enums, save pending_ticket_draft
        Agent-->>UI: Return draft summary & render HITL Confirmation Card
        Employee->>UI: Clicks "Confirm & Submit" (or replies "Yes")
        UI->>Agent: confirm_pending_ticket(session_id)
        LLM->>Agent: Tool call: create_support_ticket(..., user_confirmed=True)
        Agent->>Ticket: Persist ticket (GitHub API -> auto-failover SQLite)
        Ticket-->>Agent: Return ticket_id, tracking URL, SLA guidance
        Agent->>Agent: Clear pending_ticket_draft & record last_created_ticket
    else Flow C: Ticket Status / Follow-Up
        LLM->>Agent: Tool call: check_ticket_status(email / ticket_id)
        Agent->>Ticket: Query active backend(s) & aggregate results
        Ticket-->>Agent: Return live status, priority & technician comments
    end

    Agent->>Obs: Emit OTel span + structured JSON turn telemetry (latency, tools, confidence)
    Agent-->>UI: Return SmartDeskResponse (text, citations, tool_calls, draft/ticket)
    UI-->>Employee: Render formatted answer, citation pills, HITL card & trace inspector
```

### Detailed Execution Steps
1. **Intake:** Employee enters a message in Tab 1 (or clicks a sidebar quick prompt / HITL card button).
2. **Session Hydration:** `SmartDeskAgent` verifies the ADK session exists and synchronizes any pre-populated `employee_email` into session state using official ADK `EventActions(state_delta=...)`.
3. **LLM Intent & Tool Planning:** Google ADK's `Runner` invokes `LiteLlm(model="openai/gpt-4o")` with the enterprise system prompt, full conversation memory, and JSON schemas for the five bound tools (`ToolContext` is automatically stripped from schemas and injected at runtime).
4. **Tool Execution & Guardrails:**
   - Retrieval queries run dual dense+sparse search, RRF fusion, confidence/gap gating, and full parent-document resolution.
   - Ticket creation enforces a two-stage gate: `draft_support_ticket` validates & persists the draft; `create_support_ticket` programmatically blocks execution unless `user_confirmed=True`.
   - Status queries automatically fall back to session-stored `employee_email` so users never repeat themselves.
5. **Telemetry & Response Packaging:** `SmartDeskAgent` captures all function calls/responses, turn latency, RAG confidence, citations, and created/drafted ticket payloads into `SmartDeskResponse`, emitting structured JSON telemetry and OpenTelemetry/LangSmith spans.
6. **UI Rendering:** Streamlit renders the Markdown response, verified citation pills, interactive HITL card (if a draft is active), ticket confirmation banner (if created), and collapsible trace inspector.

---

## 7. Database & Storage Architecture

SmartDesk AI uses purpose-built storage engines tailored to each data access pattern:

### Hybrid RAG Knowledge & Indexing Data Flow

```mermaid
flowchart LR
    Master[("Canonical Master JSON (kb_entries.json · 50 Policies)")] --> Chunker["Dual-Chunk Compiler (indexer.py)"]
    Chunker -->|"Chunk 1: policy_body (50)"| Shared["100 Shared Chunks (Identical chunk_id)"]
    Chunker -->|"Chunk 2: faq_keywords (50)"| Shared
    Shared -->|"OpenAI text-embedding-3-small (1536-dim)"| Chroma[("ChromaDB HNSW Vector Store (data/chroma_db/)")]
    Shared -->|"Tokenize + Suffix Stemmer"| BM25[("BM25Okapi Pickled Index (bm25_index.pkl)")]
    Master -->|"Full Unabridged Policy Body"| DocStore[("Parent Document Store (In-Memory doc_store)")]
    Chroma --> Fusion["RRF Fusion (k=60) + Confidence Gate"]
    BM25 --> Fusion
    Fusion -->|"Resolve Winning doc_id"| DocStore
```

### Ticketing Relational Schema (`SQLite` & `GitHub Issues` Logical Model)

```mermaid
erDiagram
    TICKETS ||--o{ COMMENTS : "has"
    TICKETS {
        int id PK
        string ticket_ref UK "IT-2847 / HR-1092 / GH-42"
        string employee_email "Indexed corporate email"
        string title
        string description
        string category "IT Support | HR Policies | Facilities | Security"
        string priority "Low | Medium | High | Critical"
        string status "Open | In Progress | Resolved | Closed"
        string created_at "ISO-8601 UTC"
        string updated_at "ISO-8601 UTC"
        string url "Tracking link"
    }
    COMMENTS {
        int id PK
        string ticket_ref FK
        string author "Technician or employee email"
        string comment "Update note body"
        string created_at "ISO-8601 UTC"
    }
```

| Store | Technology & Location | Schema / Contents | Access Pattern & Production Persistence |
| :--- | :--- | :--- | :--- |
| **Canonical Policy Master** | JSON (`data/knowledge_base/kb_entries.json`, `deliberate_gaps.json`) | 50 policy records (`id`, `domain`, `category`, `title`, `keywords`, `content`, `sample_questions`) + 6 deliberate gaps | Read-only single source of truth; compiled into Markdown (`scripts/generate_kb.py`) and loaded into `doc_store` for parent-document retrieval. |
| **Dense Vector Store** | ChromaDB (`data/chroma_db/chroma.sqlite3` + HNSW binaries) | 100 chunks (`policy_body` + `faq_keywords`) with 1,536-dim OpenAI embeddings & metadata | Read-only ANN similarity search at runtime. Baked into container image or synced from GCS on Cloud Run / Vertex AI. |
| **Sparse Keyword Index** | Serialized BM25 (`data/chroma_db/bm25_index.pkl`) | Tokenized, stemmed corpus + `BM25Okapi` IDF statistics | Loaded once in memory (`< 2 ms` query scoring); regenerated deterministically from `kb_entries.json`. |
| **Ticketing Persistence** | **Primary:** GitHub Issues REST API v3<br>**Fallback:** SQLite (`data/tickets.db`) | `tickets` table (`ticket_ref`, `employee_email`, `title`, `description`, `category`, `priority`, `status`, `created_at`, `updated_at`, `url`) + `comments` table (`ticket_ref`, `author`, `comment`, `created_at`), indexed on `employee_email` & `ticket_ref` | Local/offline runs use SQLite (`IT-2847`, `HR-1092` seeded). Production GCP enables persistent **GitHub Issues** (with embedded `<!-- smartdesk_meta: {...} -->` JSON) or can swap to **Cloud SQL / Firestore** behind the `TicketingService` facade without changing any agent code. |
| **Conversational Session State** | Local: ADK `InMemorySessionService`<br>GCP: Vertex AI Agent Engine Managed Sessions | Per-session transcript + structured state keys (`employee_email`, `last_retrieval`, `pending_ticket_draft`, `last_created_ticket`) | Isolated per user session; automatically persisted across turns and scaled horizontally on Vertex AI Agent Engine. |

---

## 8. Deployment Architecture (Local Verified → GCP Enterprise Split)

SmartDesk AI runs end-to-end locally today (`http://localhost:8501` or via Docker Compose) and is pre-packaged for **Google Cloud Platform (GCP)** using an **Enterprise Split Architecture**:

```mermaid
flowchart LR
    subgraph DevCI ["Source & CI/CD Pipeline"]
        Repo["GitHub Repo (smartdesk-ai)"] --> GHA["GitHub Actions (Workload Identity Federation)"]
        GHA -->|"Build & Push UI Image"| AR["GCP Artifact Registry"]
        GHA -->|"Package & Deploy ADK Agent"| GCS["GCS Staging Bucket"]
    end

    subgraph GCP ["Google Cloud Platform (us-central1)"]
        GCS --> Vertex["Vertex AI Agent Engine (Managed Google ADK Runtime)"]
        AR --> CloudRun["Google Cloud Run (Streamlit UI · Port 8501 · Scales 0..N)"]
        Secrets["Google Secret Manager (OPENAI_API_KEY, GITHUB_TOKEN)"] -.->|"Inject Runtime Secrets"| Vertex
        Secrets -.->|"Inject Runtime Secrets"| CloudRun
        CloudRun <-->|"Authenticated IAM Call"| Vertex
        Vertex -->|"Native OTel & Logs"| GCPObs["GCP Cloud Trace + Cloud Logging + Cloud Monitoring"]
        CloudRun -->|"HTTP & App Telemetry"| GCPObs
    end

    Users(["NovaTech Employees"]) -->|"HTTPS / Optional IAP SSO"| CloudRun
    Vertex <--> OpenAI["OpenAI API (GPT-4o + Embeddings)"]
    Vertex <--> GitHubAPI["GitHub Issues API (Ticketing)"]
```

### Deployment Environments & Artifacts

| Environment | How It Runs | Packaged Artifacts |
| :--- | :--- | :--- |
| **Local Development (Active Today)** | In-process Streamlit + Google ADK + ChromaDB/BM25 + SQLite at `http://localhost:8501` | `app.py`, `.streamlit/config.toml`, `.env.example` |
| **Local Container Verification** | Single-command Docker container matching Cloud Run runtime | [`Dockerfile`](Dockerfile), [`.dockerignore`](.dockerignore), [`docker-compose.yml`](docker-compose.yml) |
| **GCP Agent Tier (Next Week)** | Managed Google ADK agent runtime on **Vertex AI Agent Engine** with native tracing & managed sessions | [`deploy/vertex_agent_app.py`](deploy/vertex_agent_app.py), [`deploy/deploy_vertex_agent.py`](deploy/deploy_vertex_agent.py) |
| **GCP Web UI Tier (Next Week)** | Serverless **Google Cloud Run** container (`2 GiB RAM`, `2 vCPU`, scale-to-zero, WebSocket-native) | [`deploy/deploy_cloud_run.sh`](deploy/deploy_cloud_run.sh) |

---

## 9. Security & Governance

```mermaid
flowchart LR
    Emp(["Employee"]) -->|"HTTPS + Optional IAP SSO"| Ingress["Cloud Run Ingress Boundary"]
    Ingress -->|"GCP IAM Auth (Runtime SA)"| AgentRT["Vertex AI Agent Engine Runtime"]

    subgraph SecretsVault ["Secret & Identity Boundary"]
        WIF["GitHub Actions WIF (Keyless CI/CD)"]
        SM["Google Secret Manager (OPENAI_API_KEY, GITHUB_TOKEN)"]
    end

    SM -.->|"Least-Privilege Secret Accessor"| AgentRT

    subgraph AIGuardrails ["Defense-in-Depth AI Guardrails"]
        AgentRT --> ConfCheck{"Zero-Hallucination Confidence Gate"}
        ConfCheck -->|"Documented Policy"| Grounded["Cited Policy Response Only"]
        ConfCheck -->|"Knowledge Gap"| DraftStage["Stage 1: draft_support_ticket (Validate Email & Enums)"]
        DraftStage --> HITLGate{"Stage 2: Programmatic user_confirmed == True?"}
        HITLGate -->|"False (Blocked in Python)"| Block["Refuse Write & Request Approval"]
        HITLGate -->|"True (Explicit Employee Approval)"| WriteAPI["Execute Ticketing Write API"]
    end
```

1. **Zero Hardcoded Secrets & Secret Manager Integration**
   - All API keys (`OPENAI_API_KEY`, `GITHUB_TOKEN`, `LANGSMITH_API_KEY`) are loaded strictly from environment variables. `.env`, `*.db`, and `data/chroma_db/` are excluded via `.gitignore` and `.dockerignore`.
   - In GCP, runtime credentials are stored in **Google Secret Manager** and mounted into Cloud Run and Vertex AI Agent Engine at runtime via `roles/secretmanager.secretAccessor`.
2. **Least-Privilege IAM & Keyless CI/CD**
   - CI/CD authentication uses **Workload Identity Federation (WIF)** (eliminating long-lived JSON service account keys), separating deployment roles (`roles/aiplatform.user`, `roles/run.admin`, `roles/artifactregistry.writer`) from minimal runtime service account roles.
3. **Enterprise Ingress & Identity**
   - Cloud Run supports **Identity-Aware Proxy (IAP)** / corporate SSO ingress so only authenticated NovaTech employees can reach the web UI, and Cloud Run authenticates to Vertex AI Agent Engine over GCP IAM.
4. **AI Safety & Defense-in-Depth Guardrails**
   - **Zero-Hallucination Grounding:** Confidence gate + deliberate gap matching forces abstention on undocumented topics (100% zero-hallucination verified).
   - **Two-Stage Programmatic HITL Safeguard:** Even if an LLM were prompt-injected into attempting a direct ticket write, `create_support_ticket` enforces `user_confirmed=True` in Python code before touching any write API.
   - **Input Validation & Scoped Queries:** Corporate email regex validation and enum normalization (`TicketCategory`, `TicketPriority`) protect backend APIs; ticket status queries scope strictly to the employee's email or explicit ticket ID.

---

## 10. Observability & Continuous Evaluation

SmartDesk AI implements full-stack observability spanning infrastructure telemetry, distributed LLM tracing, structured operational logs, and automated quality evaluation:

```mermaid
flowchart TD
    Turn["SmartDeskAgent Turn Execution (Google ADK)"] --> OTel["OpenTelemetry Span Exporter (src/observability.py)"]
    Turn --> JSONLog["Structured JSON Telemetry (log_turn_telemetry)"]
    Turn --> LS["Optional @traceable Hook (LangSmith)"]

    OTel -->|"Native ADK + LLM + Tool Spans"| Trace["GCP Cloud Trace (Latency Waterfall & Token Counts)"]
    JSONLog -->|"jsonPayload: session, tools, confidence, latency"| Logs["GCP Cloud Logging"]
    Logs --> Alerts["GCP Cloud Monitoring (P95 Latency & Escalation Alerts)"]
    LS --> LSDash["LangSmith Console (Prompt & Chain Replay)"]

    subgraph EvalCI ["Automated Quality & Regression Pipeline"]
        RetEval["tests/eval_retrieval.py (118 Queries: Hit@1, Hit@3, MRR)"] --> RetJSON["data/retrieval_eval_report.json"]
        GenEval["tests/eval_generation.py (16 Queries: GPT-4o LLM Judge)"] --> GenJSON["data/generation_eval_report.json"]
        Pytest["pytest -v (22 Unit, Live, Failover & AppTest UI Tests)"]
    end

    RetJSON --> Tab3["Streamlit Tab 3: Live Quality & Observability Explorer"]
    GenJSON --> Tab3
```

| Pillar | Implementation | What Is Captured |
| :--- | :--- | :--- |
| **Distributed Agent Tracing** | **Google Cloud Trace** (via OpenTelemetry `CloudTraceSpanExporter` in [`src/observability.py`](src/observability.py)) + **Vertex AI Agent Engine** native tracing | End-to-end turn waterfall: ADK orchestration span, GPT-4o LLM call latency & token usage, and every tool execution span (`search_knowledge_base`, `draft_support_ticket`, `create_support_ticket`, `check_ticket_status`). |
| **Structured Operational Logging** | `log_turn_telemetry()` → **Google Cloud Logging** (`jsonPayload`) | Machine-queryable JSON per turn: `session_id`, `model`, `tools_called`, `rag_confidence`, `escalation_needed`, `ticket_created_id`, `latency_ms`. Enables Cloud Monitoring log-based alerts (e.g., spike in escalations or P95 latency > 5s). |
| **LLM Chain & Prompt Tracing (Optional)** | **LangSmith** (`@traceable` when `LANGSMITH_TRACING=true`) | Visual multi-turn conversation replay, prompt diffing, and dataset experimentation. |
| **Infrastructure Health** | **Google Cloud Monitoring** (Cloud Run & Vertex AI built-in) | Request throughput, container CPU/memory, HTTP 5xx rates, cold starts, and `/_stcore/health` container healthcheck status. |
| **In-App Transparency & Quality Dashboards** | Streamlit Tab 1 Trace Inspector + Tab 3 Scorecards | Operators and auditors can inspect per-turn tool arguments/outputs in Tab 1 and review live Retrieval (118 queries) & LLM-as-a-Judge Generation (16 queries) scorecards in Tab 3. |

---

*For chronological development logs and detailed Architecture Decision Records (`AD-01` through `AD-12`), see [`journey.md`](journey.md). For setup commands and testing instructions, see [`README.md`](README.md).*
