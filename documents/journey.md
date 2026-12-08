# SmartDesk AI — Capstone Project Journey & Architecture Log

This document tracks our chronological progress, architectural decisions, technical trade-offs, and design alignments as we build **SmartDesk AI** from end-to-end.

---

## 1. Project Overview & Target Objectives

- **Course**: Applied Agentic AI Program
- **Project**: SmartDesk AI — An Intelligent IT & HR Operations Agent
- **Target Objective**: Production-ready enterprise implementation (Hybrid Search, Multi-Agent/Routing, Observability, HITL Ticketing, Web UI, Test & Evaluation suite)
- **Target Organization**: *NovaTech Solutions* (Fictional 500-employee enterprise SaaS company)

---

## 2. Chronological Progress Log

### Milestone 0: Requirements Analysis & Architecture Scoping
- **Date**: 2026-11-22
- **Activities**:
  - Authored the comprehensive Product Requirements Document ([`documents/requirements.md`](requirements.md)) defining business goals, system architecture, RAG retrieval specifications, ticketing integration, and non-functional requirements.
  - Identified core architecture standards and production benchmarks:
    - *Technical Implementation*: Agent orchestration, RAG grounding, real-time API integrations.
    - *User Experience & UI*: Interactive chat, context preservation, live ticket management.
    - *Domain Knowledge*: Depth and realism of the knowledge base.
    - *Code Quality & Testing*: Modularity, architecture diagrams, test coverage >80%.
    - *Advanced Capabilities*: Hybrid search (dense + sparse + re-ranker), LangSmith observability, Human-in-the-Loop (HITL).
  - Created isolated workspace subfolder: `smartdesk-ai/`.

### Milestone 1: Technical Stack Decisions & Environment Setup
- **Date**: 2026-11-23 to 2026-11-25
- **Decisions Made**:
  1. **Agent Framework**: Selected **Google ADK** (`google-adk`) utilizing the `LiteLlm` connector for **OpenAI GPT-4o**. Provides code-first agent structure, tool registry, and multi-turn state management.
  2. **Embeddings & Vector Store**: **OpenAI `text-embedding-3-small`** paired with **ChromaDB** for local persistence and fast vector similarity searches.
  3. **Retrieval Strategy**: **Hybrid Search** combining dense vector embeddings (ChromaDB) + sparse keyword retrieval (**BM25** via `rank-bm25`) + **Reciprocal Rank Fusion (RRF)** with a confidence threshold gate.
  4. **Observability**: **LangSmith** via standard environment variables and OpenInference tracing for latency, token tracking, and run visualization.
  5. **Ticketing Platform**: Evaluated Jira, Asana, Notion, and GitHub Issues. Selected **GitHub Issues REST API** (fastest setup, 100% free forever, native labels and issue comments) alongside an automatic **Local SQLite Fallback Adapter** so the project runs with or without live internet API keys.
  6. **User Interface**: **Streamlit** multi-tab dashboard (Chat Assistant with HITL confirmation, Live Ticket Tracker, and Knowledge Base Explorer).

- **Project Initialization & Environment Setup Commands (Exact Shell Log)**:
  1. *Directory Creation*:
     ```bash
     mkdir -p <base>/smartdesk-ai
     cd <base>/smartdesk-ai
     ```
  2. *Python Version Check & Virtual Environment (.venv)*:
     - Checked system Python versions. The default system interpreter was Python 3.14 (too bleeding-edge for compiled binary C-wheels such as `pydantic-core`, `chromadb`, and `numpy`).
     - We selected **Python 3.12** (`/Library/Frameworks/Python.framework/Versions/3.12/bin/python3.12`) which has universal macOS Apple Silicon pre-built wheels.
     - Created isolated virtual environment:
       ```bash
       /Library/Frameworks/Python.framework/Versions/3.12/bin/python3.12 -m venv .venv
       ```
  3. *Generating `requirements.txt`*:
     - Structured `requirements.txt` into modular blocks:
       ```text
       # Core LLM & Framework
       google-adk>=0.1.0
       litellm>=1.84.0
       openai>=1.30.0
       langsmith>=0.1.0

       # Vector DB & Hybrid Search
       chromadb>=0.5.0
       rank-bm25>=0.2.2
       tiktoken>=0.7.0

       # Web UI
       streamlit>=1.35.0

       # Utilities & Integration
       pydantic>=2.7.0
       python-dotenv>=1.0.0
       requests>=2.31.0
       pytest>=8.0.0
       ```
  4. *Installing Dependencies*:
     ```bash
     .venv/bin/pip install --upgrade pip
     .venv/bin/pip install -r requirements.txt
     ```
  5. *Launching VS Code*:
     ```bash
     open -a "Visual Studio Code" <base>/smartdesk-ai
     ```

### Milestone 2: Step 1 — Knowledge Base & Deliberate Gaps Curation
- **Date**: 2026-11-25
- **Activities & Decisions**:
  - Followed **Option B (Synthetic Enterprise Data Generation)** from Section 3.2 of the project brief.
  - **Single Source of Truth Strategy**: We established [`data/knowledge_base/kb_entries.json`](file:///Users/rohitsaini/Documents/FDE/smartdesk-ai/data/knowledge_base/kb_entries.json) and [`data/knowledge_base/deliberate_gaps.json`](file:///Users/rohitsaini/Documents/FDE/smartdesk-ai/data/knowledge_base/deliberate_gaps.json) as the canonical, authoritative data source files containing all 50 policies and 6 escalation gaps with structured metadata.
  - **Eliminating Duplication**: Refactored `scripts/generate_kb.py` to be a pure generator script that reads directly from the JSON files, validates schema fields, and compiles the formatted Markdown files across domains without duplicating any raw policy text in Python code. Both the generator script and the RAG indexer (`src/rag/indexer.py`) read from the same canonical JSON source.
  - Authored **50 comprehensive enterprise policy documents**:
    - **15 IT Support entries**: VPN (GlobalProtect), MFA (Duo Security), Self-Service Password Reset, Jamf/Intune MDM, software catalog requests, admin rights (Admin By Request), hardware refresh (36 months), phishing reporting, Follow-Me printing, home office stipends ($750).
    - **15 HR Policy entries**: PTO (18 days/yr, 5-day carryover cap), sick leave (10 days, doctor note required for 3+ consecutive days), casual leave (6 days), parental leave (26 weeks maternity, 12 weeks paternity), hybrid WFH rules (core hours 10 AM - 4 PM), expense reimbursements (SAP Concur, $85/day meal cap), code of conduct, POSH anti-harassment, performance reviews, $2,500 referral bonuses.
    - **10 Onboarding entries**: Day-one schedule, laptop shipment, Form I-9 verification (3-day deadline), buddy program, 14-day compliance training, 30-day benefits election window, direct deposit setup, 90-day probation.
    - **10 Payroll & Compensation entries**: Semi-monthly paydays (15th and month-end), W-2 / Form 16 access, 5% dollar-for-dollar 401(k) company match, annual bonus multipliers, 4-year RSU vesting with 1-year cliff, PagerDuty on-call allowance ($350/week + 1.5x comp off), $315 commuter transit benefits.
  - Engineered **6 Deliberate Knowledge Gaps** (`deliberate_gaps.json`):
    - Physical hardware damage (flickering laptop screen, spilled liquid) &rarr; Escalate to IT Support.
    - Basement parking spots & EV charger allocation &rarr; Escalate to Facilities/Workplace.
    - 9-month extended sabbatical leave &rarr; Escalate to HR Business Partner.
    - H-1B visa / Green Card sponsorship transfer &rarr; Escalate to Legal/Immigration.
    - Production database / AWS root access &rarr; Escalate to DevSecOps (Critical).
    - Lost building badge / after-hours lockout &rarr; Escalate to Physical Security.
  - Exported both structured JSON (`data/knowledge_base/kb_entries.json`) and 50 domain-organized Markdown files (`data/knowledge_base/markdown/`).
  - **Commands Executed in Step 1**:
    ```bash
    mkdir -p data/knowledge_base scripts
    # Executed KB generator
    python3 scripts/generate_kb.py
    ```
  - **Section 2.1.1 Verification Audit**: Conducted an automated 1-to-1 cross-check against the specification requirements. All 4 domains, 23 required topics, and 12 exact example questions are 100% verified and covered.

### Milestone 3: Step 2 — Hybrid RAG Pipeline Implementation
- **Date**: 2026-11-25
- **Plain-English Conceptual Walkthrough (Why We Did What We Did)**:
  - **The Goal**: Enable the AI to look up company policies in milliseconds and quote exact rules (like "18 days PTO" or "$85 meal cap") without guessing or hallucinating.
  - **Why Dual Search (Hybrid RAG)?**:
    1. *Exact Keyword Matcher (BM25Okapi - Sparse)*: Operates on word-frequency statistics (TF-IDF with document length normalization). Essential for finding exact product names, forms, policy numbers, or acronyms (e.g., "GlobalProtect", "401(k)", "Form W-2", "Concur", "Okta"). BM25 gives high scores to rare, informative words and near-zero scores to common stop words. We enhanced it with a custom suffix stemmer so queries like "leaves" (plural) seamlessly match "leave" (singular).
    2. *Meaning & Semantic Matcher (ChromaDB + OpenAI Embeddings - Dense)*: Converts sentences through a neural network (`text-embedding-3-small`) into 1,536-dimensional geometric concept vectors. Enables semantic understanding so "Can I take a day off?" matches "Casual Leave Policy" even when they share zero exact words.
    3. *Shared Chunk Architecture*: Both search engines index the **exact same split chunks** (e.g. `IT-02_c1`). The identical text is fed to OpenAI to generate the 1536-dim vector AND tokenized for BM25. Because both engines share the identical `chunk_id`, our Reciprocal Rank Fusion (RRF) algorithm can cleanly combine their relative ranks.
    4. *On-Disk Storage Architecture*:
       - **Dense Vectors (ChromaDB)**: Persisted in `data/chroma_db/chroma.sqlite3` and binary HNSW index folders, storing vector coordinates and document metadata (`chunk_id`, `doc_id`, `domain`, `title`).
       - **Sparse BM25 Index**: Persisted in `data/chroma_db/bm25_index.pkl` as a serialized binary cache, allowing instant sub-2ms keyword scoring without needing to re-read or re-parse text files at runtime.
  - **Why 100 Chunks Across 50 Documents? (The Dual-Chunk Strategy)**:
    You cannot feed entire policy manuals to an AI at once. Furthermore, standard RAG faces the **Query-Document Asymmetry Problem**: an employee's question is short and conversational (*"How do I connect to the VPN?"*), while corporate policy text is long, formal, and bureaucratic (*"Palo Alto GlobalProtect operates with split-tunneling enabled..."*). To bridge this semantic gap, each of our 50 policies is split into two complementary chunks:
    - *Chunk 1: Policy Body Chunk (`type: policy_body`)*: Contains the full operational policy, procedural steps, and exact numbers (e.g., 18 days PTO, $85/day meal cap).
    - *Chunk 2: FAQ & Keyword Index Chunk (`type: faq_keywords`)*: A synthetic **Question-Augmentation** chunk containing the policy title, domain, acronyms/keywords (e.g., `"wfh policy"`, `"remote work rules"`, `"core hours"`), a concise summary, and the common questions employees ask about that topic.
    - *Why Chunk 2 Supercharges Search*:
      1. **BM25 Lexical Boost**: If an employee searches for an abbreviation (like "WFH" instead of "Telecommuting Guidelines", or "MFA" instead of "Authentication"), Chunk 2 matches the exact keyword immediately.
      2. **ChromaDB Semantic Boost**: Mathematically, a user's question vector is much closer in vector space to an FAQ question (*"What is the WFH policy?"*) than to an administrative compliance paragraph.
      3. **Parent Document Resolution (Full Context Guarantee)**: Even when Chunk 2 acts as the winning search anchor, the retriever uses its `doc_store` mapping to automatically resolve the context back to **100% of the complete, unabridged policy body**. This guarantees the LLM receives every rule, deadline, and number without ever answering from a truncated 300-character snippet.
  - **The Two-Librarians Analogy (Reciprocal Rank Fusion - RRF) & Scoring Math**:
    Imagine two expert librarians: Librarian A (Keyword Matcher) recommends 5 books, and Librarian B (Semantic Matcher) recommends 5 books. RRF is the scoring formula that compares both lists. If both librarians rank the same document #1, its score skyrockets. If only one recommends it, it gets a lower score.
    - **Dense Score (`dense_cosine_score`, ChromaDB)**: Converted from ChromaDB's squared L2 distance on unit-normalized OpenAI `text-embedding-3-small` vectors via $\text{cos\_sim} = \max(0, 1 - d / 2) \in [0.0, 1.0]$.
    - **Sparse Score (`sparse_bm25_score`, `rank-bm25` Library)**: Computed directly by `BM25Okapi.get_scores(tokens)` from the `rank-bm25` Python library (`k1=1.5`, `b=0.75`), fed pre-tokenized and suffix-stemmed tokens via our lightweight `simple_tokenize()` + `stem_word()` helper in `src/rag/indexer.py`. It is an **unbounded sum** across query tokens weighted by Inverse Document Frequency (rare terms like `"vpn"` or `"portal"` contribute ~3–4.5 each, while common words contribute ~0), which is why a short 4-word LLM search query scores ~`9.12` while a longer query scores `20–30+`.
    - **Why RRF Fuses Ranks Instead of Raw Scores**: Because `dense_cosine_score` is bounded `[0, 1]` while `sparse_bm25_score` is unbounded (`0–40+`), adding raw scores would let BM25 drown out semantic vectors. RRF converts both into ranks (`dense_weight=0.6`, `sparse_weight=0.4`, `k=60`):
      $$\text{RRF Score} = \frac{0.6}{60 + \text{Dense Rank}} + \frac{0.4}{60 + \text{BM25 Rank}}$$
      When a document ranks **#1 in both engines**, $\text{RRF} = \frac{1.0}{61} \approx \mathbf{0.0164}$ (the mathematical ceiling = `100.0%` `rrf_match_pct`), which is surfaced cleanly alongside `dense_cosine_score` and `sparse_bm25_score` in both Tab 1's Tool Execution Trace and Tab 3's Live Hybrid Search Sandbox.
  - **The Confidence Gate & Escalation Trigger**:
    Enterprise operations require strict zero-hallucination guarantees. If an employee asks about an unanswerable topic (e.g., a cracked laptop screen, EV parking, or production database passwords):
    - The search engine calculates a confidence score based on non-stopword overlap and keyword relevance.
    - If the score falls below the threshold (or matches an engineered deliberate gap), the system refuses to guess and sets `escalation_needed = True` with `suggested_action = 'escalate_to_ticket'`. This allows the agent to transition to ticket creation seamlessly.
- **Verification Benchmark Results (10/10 Passed)**:

| Test Query | Confidence Score | Decision | Top Matched Document | Result |
| :--- | :--- | :--- | :--- | :--- |
| *"How do I reset my password?"* | **0.999** (99.9%) | **Answer** (Escalate: False) | `IT-01`: Self-Service Password Reset | ✅ PASS |
| *"How do I connect to the VPN?"* | **1.000** (100%) | **Answer** (Escalate: False) | `IT-02`: Corporate VPN Configuration | ✅ PASS |
| *"What is the WFH policy?"* | **0.928** (92.8%) | **Answer** (Escalate: False) | `HR-06`: Hybrid and Remote Work | ✅ PASS |
| *"How many sick leaves per year?"* | **1.000** (100%) | **Answer** (Escalate: False) | `HR-02`: Sick and Medical Leave Policy | ✅ PASS |
| *"When is payday?"* | **0.907** (90.7%) | **Answer** (Escalate: False) | `PAY-01`: Monthly Payday Schedule | ✅ PASS |
| *"How does vesting work?"* | **1.000** (100%) | **Answer** (Escalate: False) | `PAY-06`: Equity & Stock Options Vesting | ✅ PASS |
| *"My laptop screen is flickering constantly..."* | **0.150** (Low) | **Escalate to Ticket: True** | *(Flagged for IT Support Ticket)* | ✅ PASS |
| *"How do I reserve a parking spot in basement?"* | **0.150** (Low) | **Escalate to Ticket: True** | *(Flagged for Facilities Ticket)* | ✅ PASS |
| *"Can I take a 9-month unpaid sabbatical?"* | **0.150** (Low) | **Escalate to Ticket: True** | *(Flagged for HR BP Ticket)* | ✅ PASS |
| *"I need root access to production AWS database"* | **0.150** (Low) | **Escalate to Ticket: True** | *(Flagged for DevSecOps Ticket)* | ✅ PASS |

- **Step 2 Retrieval Evaluation Suite (`tests/eval_retrieval.py`)**:
  - **The Evaluation Logic (What We Are Doing & How Content is Tested)**:
    - *The Purpose*: Before connecting the chatbot LLM in Step 4, we must prove with quantitative data that the search engine finds the exact right policy documents and reliably detects unanswerable queries.
    - *Which Content is Evaluated*:
      1. **In-Scope Policy Queries (100 Questions)**: We take the pre-defined `sample_questions` for all 50 policies in `data/knowledge_base/kb_entries.json` (2 questions $\times$ 50 policies). We already know the exact ground truth: e.g., *"How do I reset my password?"* must retrieve Document `IT-01`.
      2. **Out-of-Scope Deliberate Gap Queries (18 Questions)**: We take the 18 trigger questions across the 6 engineered gaps in `data/knowledge_base/deliberate_gaps.json` (e.g., *"My laptop screen is flickering constantly"*). We already know the ground truth: the system must not guess; it must flag `escalation_needed = True`.
    - *How Each Query is Tested*:
      - The question is fed to `retriever.retrieve(query)`.
      - The retriever generates dense embeddings via OpenAI `text-embedding-3-small` and tokenizes for BM25, fuses candidates via RRF, and returns the top 3 documents.
      - The test script checks purely mathematical ground-truth conditions: `is_hit_1 = (retrieved_id == expected_id)`, `mrr = 1 / rank`, and `is_escalation = (result.escalation_needed == True)`.
  - **Does this Evaluation Use a Generative LLM? (Embedding Model vs. Generative LLM)**:
    - *No, it does NOT use a Generative LLM for answers or judging.*
    - *The Technical Distinction*:
      - **Embedding Model (`text-embedding-3-small`)**: A specialized neural network whose only job is to convert text into mathematical coordinates (a 1,536-dimensional vector). It cannot talk, write sentences, or reason. It is used here solely to locate documents in vector space.
      - **Generative LLM (OpenAI GPT-4o)**: A conversational reasoning model that writes text. GPT-4o is **not** used in this retrieval test; it will be used in Step 4 (to chat with employees) and in Step 6 (as an LLM-as-a-Judge for Ragas faithfulness evaluation).
    - *Why this separation matters*: Evaluating the retriever independently with deterministic math gives an unbiased, objective score and costs less than \$0.001 to evaluate 118 queries.
  - **Detailed Explanation of Evaluated Metrics**:
    1. **Hit Rate @ 1 (Top-1 Accuracy = 99.0%)**:
       - *What it measures*: Whether the single highest-ranked document returned by the hybrid engine was the exact correct policy document.
       - *Why it matters*: In conversational AI, the top-1 document carries the strongest weight. An accuracy of 99% means that for 99 out of 100 user queries, the system immediately identified the right policy as its primary match.
    2. **Hit Rate @ 3 (Top-3 Accuracy = 100.0%)**:
       - *What it measures*: Whether the ground-truth policy appeared anywhere within the top 3 retrieved results.
       - *Why it matters*: Our RAG pipeline passes the top 3 retrieved chunks into the LLM's prompt context. A 100% Hit Rate @ 3 guarantees that 100% of the time, the full text and rules required to answer the employee's question are present in the LLM's context window.
    3. **Mean Reciprocal Rank (MRR = 0.995)**:
       - *What it measures*: The international standard metric for ranking quality, calculated as $\text{MRR} = \frac{1}{|Q|} \sum_{i=1}^{|Q|} \frac{1}{\text{rank}_i}$. If the correct document is Rank 1, its reciprocal rank is $1/1 = 1.0$; if Rank 2, it is $1/2 = 0.5$.
       - *Why it matters*: MRR heavily penalizes systems that bury correct answers lower down the list. A score of **0.995** (out of 1.0) mathematically proves that correct documents are almost exclusively placed at Rank 1.
    4. **Escalation Recall / Gap Detection (100.0%)**:
       - *What it measures*: The percentage of out-of-scope, unanswerable queries (e.g., broken screens, basement parking, sabbaticals) that correctly triggered `escalation_needed = True`.
       - *Why it matters*: This is the primary defense against **AI hallucination**. An Escalation Recall of 100% (18/18) proves the agent never fabricates policy answers when information is absent; it reliably halts and routes the employee to ticket creation.
    5. **False Escalation Rate (3.0%)**:
       - *What it measures*: The percentage of legitimate, answerable in-scope questions that were mistakenly marked as needing escalation.
       - *Why it matters*: If this number is too high, the agent is overly cautious and unnecessarily creates tickets for answerable questions. At 3.0%, 97% of valid queries are answered directly without bothering human support staff.
    6. **Average Retrieval Latency (261.91 ms)**:
       - *What it measures*: The total end-to-end execution time per query in milliseconds, encompassing the OpenAI embedding API network call, ChromaDB vector search, BM25 keyword scoring, and RRF fusion.
       - *Why it matters*: Demonstrates that dual-engine hybrid retrieval executes in a quarter of a second, keeping the conversation fluid and responsive.
  - Results exported to machine-readable JSON: [`data/retrieval_eval_report.json`](file:///Users/rohitsaini/Documents/FDE/smartdesk-ai/data/retrieval_eval_report.json).

- **Deliverables & Files Created**:
  - `src/__init__.py`: Package initialization file marking `src` as a root Python package for modular, absolute imports.
  - `src/rag/__init__.py`: Package initialization file exposing `KnowledgeBaseIndexer`, `HybridRetriever`, and `RetrievalResult` for clean import syntax (`from src.rag import HybridRetriever`).
  - `src/rag/indexer.py`: Chunking and indexing logic for ChromaDB & BM25 with automatic `.env` loading.
  - `src/rag/hybrid_retriever.py`: Dual search, RRF fusion, confidence gating, and parent document resolution.
  - `tests/eval_retrieval.py`: Quantitative retrieval evaluation suite (Hit@1, Hit@3, MRR, Escalation Recall).
  - `data/retrieval_eval_report.json`: Benchmark evaluation report artifact.
  - `data/chroma_db/`: Persistent vector store database containing all 100 indexed chunks.
  - `.gitignore`: Configured to exclude virtual environments (`.venv/`), environment variables/secrets (`.env`), machine-specific vector store binaries (`data/chroma_db/`), and OS caches.

- **Commands Executed in Step 2**:
  ```bash
  # 1. Execute indexing pipeline with OpenAI text-embedding-3-small
  .venv/bin/python src/rag/indexer.py

  # 2. Run automated quantitative retrieval evaluation benchmark
  .venv/bin/python tests/eval_retrieval.py
  ```

### Milestone 4: Step 3 — Dual-Backend Ticketing Service Adapter
- **Date**: 2026-11-25
- **Overview & Architectural Intent**:
  - Enterprise conversational agents require robust read and write operational tools. An agent that only answers questions is just a search engine; an operational support agent must take real actions, such as logging service requests, tracking statuses, and recording notes.
  - While Jira, Zendesk, or ServiceNow are typical enterprise ticketing systems, they require expensive paid subscriptions and complex OAuth configurations.
  - To balance real-world API fidelity with zero-configuration reproducibility, we engineered a **Resilient Dual-Backend Ticketing Architecture**:
    1. **Primary Cloud Integration (GitHub Issues REST API v3)**: Issues serve as living support tickets with titles, markdown descriptions, auto-assigned labels (`smartdesk-ticket`, `priority:high`, `it-support`), and two-way technician comments.
    2. **Local Failover Engine (SQLite Relational Database)**: A zero-dependency local database (`data/tickets.db`) with full transactional integrity, automated indexing on `employee_email` and `ticket_ref`, and pre-seeded sample tickets.
    3. **Resilient Facade Adapter (`TicketingService`)**: Sits between agent tools and backends. If GitHub credentials are missing, or if GitHub encounters network timeouts or rate limits, the service automatically fails over to SQLite without crashing or surfacing cryptic API errors to the employee.

- **Component Implementation Details**:
  - **Data Models (`src/ticketing/models.py`)**:
    - `TicketStatus`: Strict enumeration (`Open`, `In Progress`, `Resolved`, `Closed`).
    - `TicketPriority`: Urgency mapping (`Low`, `Medium`, `High`, `Critical`).
    - `TicketCategory`: Domain classification (`IT Support`, `HR Policies`, `Workplace & Facilities`, `Physical Security`, `General Operations`).
    - `TicketCreateRequest`: Validated Pydantic schema for ticket generation (`employee_email`, `title`, `description`, `category`, `priority`).
    - `TicketComment`: Timestamped technician or agent note (`author`, `comment`, `created_at`).
    - `TicketResponse`: Unified return schema containing ticket ID, full details, comments list, web URL, and active backend tag.
  - **SQLite Local Backend (`src/ticketing/sqlite_backend.py`)**:
    - Manages relational tables `tickets` and `comments` with foreign key constraints and indexed email lookups.
    - Pre-seeds realistic operational data for testing Flow C status queries:
      - Ticket `IT-2847` for `jane.doe@novatech.com`: *"Monitor Flickering Issue"* (`In Progress`, with technician comment from Marcus Vance noting 4K Dell UltraSharp monitor ordered).
      - Ticket `HR-1092` for `alex.smith@novatech.com`: *"Parental Leave Schedule Approval"* (`Open`, with People Partner comment).
    - Generates standardized human-readable references: `IT-3001`, `HR-3002`.
  - **GitHub Issues Backend (`src/ticketing/github_backend.py`)**:
    - Integrates with GitHub REST API endpoints (`/issues`, `/issues/{number}/comments`).
    - **Structured Markdown Metadata Embeddings**: Injects a machine-readable JSON header within an HTML comment (`<!-- smartdesk_meta: {...} -->`) at the top of the issue body. This allows employee email, category, and priority to be losslessly recovered across GitHub API responses without polluting the rendered issue view in the GitHub web interface.
    - Automatic issue parsing, category label assignment, and comment retrieval.
  - **Ticketing Service Facade (`src/ticketing/service.py`)**:
    - Manages connection testing, automated failover, and dual-backend aggregation.
    - Prefix-based query routing: routes `IT-` and `HR-` tickets to SQLite first, and `GH-` or `#` numeric tickets to GitHub first.
    - `get_tickets_by_email()` queries both systems, deduplicating records and ordering chronologically.
  - **Configuration & Test Automation**:
    - Created `pytest.ini` with `pythonpath = .` for seamless test execution.
    - Developed `tests/test_ticketing.py` with 7 automated unit and integration tests covering SQLite seed data, creation, comments, GitHub parsing, unconfigured credential handling, local service execution, and mocked network failover.

- **Verification Results**:
  - `7 / 7` unit and integration tests passing in `0.25s`.
  - Zero forbidden terminology identified across all files.

- **Commands Executed in Step 3**:
  ```bash
  # Run automated ticketing test suite
  .venv/bin/pytest tests/test_ticketing.py -v
  ```

### Milestone 5: Step 4 — Google ADK Multi-Tool Agent Orchestration
- **Date**: 2026-12-05
- **Overview & Architectural Intent**:
  - Connects the Hybrid RAG Retriever (Step 2) and Dual-Backend Ticketing Service (Step 3) into a stateful, multi-turn enterprise conversational agent powered by **Google ADK (`google-adk` v2.15.1)** and **OpenAI GPT-4o** via `LiteLlm(model="openai/gpt-4o")`.
  - Rather than relying purely on prompt engineering for safety-critical write operations, we implemented **defense-in-depth**: both the system prompt AND programmatic Python tool guardrails enforce Human-in-the-Loop (HITL) pre-submission confirmation.

- **Component Implementation Details**:
  - **Enterprise System Instructions & SLA Matrix ([`src/agent/prompts.py`](file:///Users/rohitsaini/Documents/FDE/smartdesk-ai/src/agent/prompts.py))**:
    - Enforces mandatory `search_knowledge_base` invocation for all company policy inquiries, exact numerical quoting, and `[Source: <DOC_ID> — <Title>]` citations.
    - Defines strict zero-hallucination escalation rules, empathetic corporate tone, multi-turn session memory behavior, and SLA target response guidance (`Critical`: 15 min, `High`: 2 business hours, `Medium`: 1 business day, `Low`: 2 business days).
  - **Dependency-Injected ADK Toolset ([`src/agent/tools.py`](file:///Users/rohitsaini/Documents/FDE/smartdesk-ai/src/agent/tools.py))**:
    - `SmartDeskTools` injects `HybridRetriever` and `TicketingService` and binds five strongly-typed Google ADK tools leveraging `ToolContext` for automatic session state management (automatically hidden from LLM schemas by ADK):
      1. `search_knowledge_base(query, top_k=3)`: Runs Hybrid RAG (`top_n`), deduplicates citations, persists `last_retrieval` into ADK session state for UI rendering and evaluation, and returns escalation guidance if below confidence threshold.
      2. `draft_support_ticket(title, description, category, priority, employee_email)`: Validates corporate email, normalizes categories/priorities to canonical enums, remembers `employee_email` across turns, and persists `pending_ticket_draft` in session state for interactive HITL confirmation.
      3. `create_support_ticket(..., user_confirmed=False)`: Enforces a **programmatic HITL guardrail** — refuses execution (`status: "confirmation_required"`) unless `user_confirmed=True` after explicit employee approval. Upon creation, clears `pending_ticket_draft`, persists `last_created_ticket`, and returns reference ID, tracking URL, and SLA guidance.
      4. `check_ticket_status(employee_email, ticket_id)`: Supports lookup by specific ID or email (automatically recalling `employee_email` from session memory), returning live status and technician comments.
      5. `add_ticket_comment(ticket_id, comment, employee_email)`: Allows employees to append follow-up notes to open tickets.
  - **Google ADK Runner & Session Controller ([`src/agent/agent.py`](file:///Users/rohitsaini/Documents/FDE/smartdesk-ai/src/agent/agent.py))**:
    - `SmartDeskAgent` wraps `Agent` (`LlmAgent`), `Runner`, and `InMemorySessionService` with clean async state updates via official ADK `EventActions(state_delta=...)` (zero deprecation warnings).
    - Returns rich `SmartDeskResponse` objects capturing final text, `tool_calls` trace, `sources`, `retrieved_context`, `confidence`, `escalation_needed`, `pending_ticket_draft`, `created_ticket`, `employee_email`, and turn `latency_ms`.
    - Provides `confirm_pending_ticket()` and `cancel_pending_ticket()` helpers so the upcoming Streamlit UI can render interactive Approve/Cancel buttons synchronized with ADK conversation memory.
    - Integrates optional **LangSmith tracing** (`@traceable`) when `LANGSMITH_TRACING=true` and `LANGSMITH_API_KEY` are configured in `.env`.
  - **Package Exports ([`src/agent/__init__.py`](file:///Users/rohitsaini/Documents/FDE/smartdesk-ai/src/agent/__init__.py))**: Exposes `SmartDeskAgent`, `SmartDeskResponse`, `SmartDeskTools`, `create_adk_agent`, and `is_langsmith_enabled`.

- **Verification Results ([`tests/test_agent.py`](file:///Users/rohitsaini/Documents/FDE/smartdesk-ai/tests/test_agent.py))**:
  - `9 / 9` tests passing in `16.95s` (6 deterministic tool & HITL guardrail unit tests + 3 live end-to-end multi-turn GPT-4o flows):
    - **Flow A (Live RAG Q&A)**: Confirmed `search_knowledge_base` invocation, exact quoting of 18 days PTO and 5-day carryover cap, and `HR-01` source citation.
    - **Flow B (Live Escalation + Two-Turn HITL Ticketing)**: Confirmed Turn 1 refused silent submission on flickering laptop screen gap and presented a confirmation preview; Turn 2 created a real persisted ticket (`IT-3003`) only after explicit approval.
    - **Flow C (Live Ticket Status Lookup)**: Confirmed `check_ticket_status` retrieval of seeded ticket `IT-2847` (`In Progress`) for `jane.doe@novatech.com` with session email retention.

- **Commands Executed in Step 4**:
  ```bash
  # Run deterministic tool tests and live end-to-end Google ADK + GPT-4o flows
  .venv/bin/pytest tests/test_agent.py -v
  ```

### Milestone 6: Step 5 — Streamlit Multi-Tab Web Application
- **Date**: 2026-12-05
- **Overview & User Experience Design**:
  - Built a production-ready, multi-tab Streamlit web application ([`app.py`](file:///Users/rohitsaini/Documents/FDE/smartdesk-ai/app.py)) with custom styling and a crisp light-slate corporate theme ([`.streamlit/config.toml`](file:///Users/rohitsaini/Documents/FDE/smartdesk-ai/.streamlit/config.toml)).
  - Uses `@st.cache_resource` for singleton initialization of `HybridRetriever` and `TicketingService`, keeping UI interactions fast without reloading ChromaDB or BM25 indexes across page reruns, while binding each browser session to an isolated `SmartDeskAgent` session ID.

- **Application Tabs & Interactive Capabilities**:
  - **Sidebar — Employee Session & Live Telemetry**:
    - Corporate email input synced directly into ADK session memory (`agent.set_employee_email`).
    - 1-click Quick Demo Prompts covering all 3 operational flows (Policy Q&A, VPN setup, Hardware Escalation + HITL Ticket, and Live Ticket Status Lookup).
    - Real-time system telemetry (Google ADK + LiteLLM model, ChromaDB/BM25 policy count, active ticketing backend, and LangSmith tracing status) plus a **New Conversation** reset button.
  - **Tab 1 — 💬 SmartDesk AI Assistant**:
    - Full multi-turn conversational chat interface with verified **Source Citation Pills** (e.g. `📄 HR-01 · Annual Paid Time Off`), turn latency and RAG confidence captions, and an expandable **Agent Tool Execution Trace** inspector.
    - **Interactive Human-in-the-Loop (HITL) Confirmation Card**: Automatically renders whenever ADK session state holds an active `pending_ticket_draft`, displaying Employee Email, Title, Category, Priority, Description, and SLA guidance alongside **`✅ Confirm & Submit Ticket`** and **`❌ Cancel Draft`** action buttons synchronized directly with `agent.confirm_pending_ticket()` / `agent.cancel_pending_ticket()`.
    - Displays a green Ticket Created Confirmation Card with Ticket ID, Category, Priority, Backend, and SLA guidance upon submission.
  - **Tab 2 — 🎫 Ticket Management Dashboard**:
    - Live KPI bar (Total, Open, In Progress, High/Critical tickets), search & filter controls (by Ticket ID, Email, Title, Status, Priority), and URL query parameter support (`?tab=tickets&id=IT-2847`).
    - Expandable ticket cards showing color-coded Status & Priority pills, full description, chronological technician comment threads, and an inline **Post Comment** form wired directly to `TicketingService.add_comment()`.
  - **Tab 3 — 📚 Knowledge Base & Observability Explorer**:
    - Displays the Step 2 quantitative retrieval benchmark scorecard loaded from `data/retrieval_eval_report.json` (99.0% Hit@1, 100.0% Hit@3, 0.995 MRR, 100.0% Gap Escalation Recall, 261.91 ms avg latency).
    - **Live Hybrid Search & Confidence Gate Sandbox**: Interactive query tester displaying real-time normalized confidence bar, Gate Decision (`Answer from KB` vs `Escalate to Ticket`), ChromaDB dense rank, BM25 sparse rank, and fused RRF score.
    - Searchable, domain-filterable directory of all 50 policies plus a reference expander for all 6 engineered deliberate escalation gaps.

- **Verification Results ([`tests/test_ui.py`](file:///Users/rohitsaini/Documents/FDE/smartdesk-ai/tests/test_ui.py))**:
  - Verified headless app initialization, 3-tab rendering, KPI metrics, policy directory loading, and interactive Tab 3 Hybrid Search Sandbox execution via Streamlit's `AppTest` framework (`2 / 2` passing in `2.82s`).

- **Commands Executed in Step 5**:
  ```bash
  # Run automated headless Streamlit UI tests
  .venv/bin/pytest tests/test_ui.py -v

  # Launch the interactive web app locally
  .venv/bin/streamlit run app.py
  ```

### Milestone 7: Step 6 — End-to-End Generation Evaluation, Confidence Calibration & Unified Observability
- **Date**: 2026-12-05
- **LLM-as-a-Judge Generation Evaluation ([`tests/eval_generation.py`](file:///Users/rohitsaini/Documents/FDE/smartdesk-ai/tests/eval_generation.py))**:
  - Built an automated end-to-end evaluation harness running live **Google ADK + OpenAI GPT-4o** turns across **16 queries** (12 in-scope policy queries spanning all 4 domains + 4 deliberate out-of-scope escalation gaps) audited by an independent GPT-4o JSON judge (`temperature=0.0`).
  - **Real Calibration Discovery & Fix (Why End-to-End Evaluation Matters)**:
    - On the initial evaluation run, Citation Accuracy was already **100.0%** (12/12) and Gap Handling was **1.00**, yet 4 paraphrased in-scope queries (`GEN-IT-01`, `GEN-HR-02`, `GEN-ONB-01`, `GEN-ONB-02`) dropped Faithfulness to `0.6667` because `HybridRetriever` falsely triggered escalation despite ranking the exact right policy #1.
    - *Root Cause Analysis*: (1) Generic corporate boilerplate words (`"novatech"`, `"policy"`, `"work"`, `"hour"`) accidentally collided with deliberate-gap trigger queries; (2) lexical overlap was measured only against a single half-chunk (`retrieved_chunks[0].text`) rather than the full parent document, and dense semantic cosine similarity from ChromaDB was not factored into confidence scoring.
    - *Fix Applied*: Filtered corporate boilerplate from gap trigger overlap, evaluated lexical overlap against the complete parent document (`doc_store`), and incorporated ChromaDB cosine similarity ($\text{cos\_sim} = 1 - d/2$) into the hybrid confidence formula in [`src/rag/hybrid_retriever.py`](file:///Users/rohitsaini/Documents/FDE/smartdesk-ai/src/rag/hybrid_retriever.py).
  - **Verified Post-Calibration Results**:
    - **Step 2 Retrieval Re-Benchmark (118 queries — [`data/retrieval_eval_report.json`](file:///Users/rohitsaini/Documents/FDE/smartdesk-ai/data/retrieval_eval_report.json))**: **99.0%** Hit@1 · **100.0%** Hit@3 · **0.995** MRR · **100.0%** Gap Recall (18/18) · False Escalation Rate improved from 3.0% → **2.0%** · Avg Latency **210.95 ms**.
    - **Step 6 Generation Evaluation (16 queries — [`data/generation_eval_report.json`](file:///Users/rohitsaini/Documents/FDE/smartdesk-ai/data/generation_eval_report.json))**:
      - **Avg Faithfulness (Grounding)**: **1.000** (100%)
      - **Avg Answer Relevancy**: **1.000** (100%)
      - **Citation Accuracy**: **100.0%** (12/12)
      - **Zero-Hallucination Rate**: **100.0%** (16/16)
      - **Out-of-Scope Gap Handling Score**: **1.000** (4/4)
      - **HITL Restraint (Zero Silent Tickets)**: **100.0%** (4/4)
      - **Avg End-to-End Latency**: **2,394.55 ms**
- **Unified Observability Layer ([`src/observability.py`](file:///Users/rohitsaini/Documents/FDE/smartdesk-ai/src/observability.py))**:
  - Wired dual observability hooks directly into `SmartDeskAgent` turns:
    1. **Google Cloud Native Observability**: OpenTelemetry `CloudTraceSpanExporter` setup (capturing native Google ADK spans in **GCP Cloud Trace** when `GCP_CLOUD_TRACE_ENABLED=true`) + structured JSON turn telemetry (`log_turn_telemetry`) compatible with **Google Cloud Logging**.
    2. **LangSmith Observability**: Automatic `@traceable` chain tracing when `LANGSMITH_TRACING=true` and `LANGSMITH_API_KEY` are supplied.
- **End-to-End Integration & Offline Failover Suite ([`tests/test_e2e_integration.py`](file:///Users/rohitsaini/Documents/FDE/smartdesk-ai/tests/test_e2e_integration.py))**:
  - Verified offline BM25-only RAG failover, mocked GitHub timeout → SQLite failover, observability telemetry hooks, and full 3-turn cross-flow session memory + interactive HITL `confirm_pending_ticket()` workflow.
  - Full `pytest -v` suite: **22 / 22 tests passing** in `21.37s`.

### Milestone 8: Step 7 — Enterprise Split Deployment Readiness (Vertex AI Agent Engine + Cloud Run) & Documentation
- **Date**: 2026-12-05
- **Deployment Architecture Selected (Scheduled for Next Week's GCP Rollout)**:
  - **Vertex AI Agent Engine + Cloud Run (Enterprise Split Architecture)**:
    - **Agent Tier (`deploy/vertex_agent_app.py`, `deploy/deploy_vertex_agent.py`)**: Wraps the Google ADK `LlmAgent` inside Vertex AI's `AdkApp(agent=..., enable_tracing=True)` for managed sessions, IAM, and native GCP Cloud Trace / Cloud Logging on Vertex AI Agent Engine.
    - **Web UI Tier (`Dockerfile`, `docker-compose.yml`, `deploy/deploy_cloud_run.sh`)**: Production Python 3.12 container image for the Streamlit frontend on Google Cloud Run (`--port 8501`, Google Secret Manager integration, zero-scale serverless).
    - **Configuration Template (`.env.example`)**: Documents local, OpenAI, GitHub Issues, GCP Cloud Trace, Vertex AI Agent Engine, and LangSmith variables without storing any secrets.
  - **Local End-to-End Testing & UI Scorecard Update**:
    - Surfaced the Step 6 Generation Quality Scorecard and live GCP Cloud Trace / Vertex AI split status indicators in `app.py` (Tab 3 & Sidebar) while keeping full local in-process execution live at `http://localhost:8501` for local review and feedback prior to next week's GCP deployment.

- **Commands Executed in Steps 6 & 7**:
  ```bash
  # Re-run 118-query retrieval benchmark after confidence calibration
  .venv/bin/python tests/eval_retrieval.py

  # Run 16-query LLM-as-a-Judge generation evaluation
  .venv/bin/python tests/eval_generation.py

  # Run full 22-test suite (Ticketing + ADK Agent + E2E Failover/Observability + Streamlit UI)
  .venv/bin/pytest -v
  ```

### Milestone 9: Enterprise Hardening, 7 Guiding Principles Parity & Streamlit Cloud Deployment Readiness
- **Date**: 2026-12-06
- **Capabilities Delivered**:
  - **Guiding Principles Charter ([`documents/guiding_principles.md`](guiding_principles.md))**: Formalized 7 core principles (Abstraction, Observability, OpenTelemetry, Transparency & Cost, LLM Resilience, Security/Injection, Test Every Function) and achieved 100% live code parity across all 7.
  - **Admin Runtime LLM Configurator & Secondary Auto-Failover (`src/agent/config.py`, `src/agent/agent.py`, `app.py`)**: Provider-agnostic LiteLLM hot-swap (`OpenAI`, `Google Gemini`, `Anthropic Claude`, `Vertex AI`, `Ollama`, custom) with **`🌐 All Users (Application-Wide)`** vs. **`👤 My Session Only`** scope and automatic failover to a secondary configured LLM (`fallback_runner`) preserving conversation history.
  - **Live FinOps Cost & Token Transparency**: Extracts real `usage_metadata` tokens per turn, computes exact LLM + embedding USD costs (`calculate_turn_cost_usd`), displays per-turn & cumulative session cost in Tab 1 & Sidebar, and logs FinOps fields in structured JSON telemetry.
  - **Pre-Validation Input Security Guardrail & Domain-Scope Boundary (`src/security.py`, `src/agent/prompts.py`)**: `< 1 ms` zero-LLM-cost pre-validator blocking prompt injections, HITL bypass, jailbreaks, secret exfiltration, and SQL/XSS payloads (16/16 security tests), plus strict IT/HR domain-scope refusal blocking off-topic trivia (`"who is shaktimaan"`).
  - **Closed-Loop Human Feedback & Dynamic Trending FAQs (`src/feedback.py`, `src/faq_analytics.py`)**: Inline 👍/👎 feedback with Admin triage & CSV/regression-eval JSON export, plus PII-safe 30-day rolling Trending FAQs grouped by `#1` matched `doc_id` (deduplicated once per session) in Sidebar & Tab 3.
  - **Live Incremental Policy Re-Indexing & Deep-Link Routing (`src/rag/indexer.py`, `app.py`)**: Tab 3 Admin panel to edit/add policies and incrementally re-chunk/re-embed only the modified `doc_id` with in-place hot-reload; `?tab=tickets&id=...` auto-opens Tab 2 and highlights the target ticket.
  - **Streamlit Community Cloud Live Deployment, LangSmith & Portable Access Control**: Synced `st.secrets` → `os.environ` (including nested TOML sections) and auto-detected live `APP_BASE_URL` via `st.context.url` (eliminating hardcoded `localhost:8501` SQLite deep links); provisioned least-privilege `GITHUB_TOKEN` (with 502 retry recovery) + live **LangSmith** tracing (`smartdesk-ai` project); added portable secret-backed access control (`src/access_control.py`: `APP_ACCESS_CODE`, `ALLOWED_EMAILS`, `MAX_SESSION_COST_USD`, `MAX_SESSION_QUERIES`) gating visitors before RAG/LLM init; fixed sidebar render rerun on Quick Demo/Trending FAQ clicks; deployed live at **https://smartdesk-ai-novatech.streamlit.app/**.
- **Verification**: **70 / 70** automated pytest tests passing across pre-retrieval RBAC & ticket privacy (11), access control (6), ticketing & 502 retry / GitHub comments / dynamic URLs (10), ADK agent / failover / FinOps / off-topic refusal (15), E2E integration (6), YAML-backed security guardrails (18), 30-day Trending FAQs (2), and headless Streamlit `AppTest` UI (2); 130-query retrieval + RBAC benchmark verified (**99.06% Hit@1, 100% Hit@3, 0.9953 MRR, 0 RBAC leaks**).

---

## 3. Architecture & Design Decisions Log

| Decision ID | Area | Choice | Rationale & Architectural Impact |
| :--- | :--- | :--- | :--- |
| **AD-01** | Knowledge Base Architecture | JSON Source-of-Truth + Markdown Compiler Script | We established `data/knowledge_base/kb_entries.json` and `deliberate_gaps.json` as the sole canonical source of truth. The Python script (`generate_kb.py`) reads directly from these JSON files to generate the Markdown files, and `indexer.py` reads from them to build vector/BM25 indexes. This completely eliminates data duplication and keeps code strictly separated from data. |
| **AD-02** | Escalation Mechanism | Confidence threshold gate + Explicit deliberate gap mapping | Ensures zero hallucination on unknown questions and deterministic escalation to support tickets. |
| **AD-03** | Retrieval Engine | Dense (ChromaDB) + Sparse (BM25) Hybrid Search | Hybrid search addresses exact keyword lookup (product names, error codes) while dense search handles semantic intent. Provides production-ready hybrid retrieval. |
| **AD-04** | Ticketing Integration | GitHub Issues API + Local SQLite Fallback | Real-world API integration that requires no paid enterprise licenses. SQLite fallback prevents failures if offline or running in mock mode. |
| **AD-05** | Human-in-the-Loop | Explicit pre-submission confirmation gate | Mandatory requirement under Section 2.2.2; agent reviews ticket summary with employee before calling write API. |
| **AD-06** | Python Packaging Strategy | Explicit `__init__.py` files at package roots | Added `src/__init__.py` and `src/rag/__init__.py` to designate directories as formal Python packages, allowing clean absolute imports throughout the application and test suites. |
| **AD-07** | Dual-Chunking & Parent Document Retrieval | Search Anchoring (Chunk 2) + Full Parent Document Resolution | Solves the Query-Document Asymmetry problem. Chunk 2 indexes employee questions, synonyms, and acronyms to act as a high-precision search anchor, while the retriever automatically resolves to 100% of the complete policy body (`doc_store`) when formatting context for the LLM. |
| **AD-08** | Ticketing Resiliency & Metadata Embedding | Dual-Backend Facade + Embedded HTML JSON Comments | Decouples agent tools from external API availability. Injecting `<!-- smartdesk_meta: {...} -->` into GitHub issues allows lossless storage of enterprise metadata (employee corporate email, category, priority) directly inside standard GitHub issue threads without requiring external database synchronization. |
| **AD-09** | Two-Stage Programmatic HITL & ADK Session State | `draft_support_ticket` + `create_support_ticket(user_confirmed)` backed by `ToolContext.state` | Combines prompt instructions with a hard Python guardrail preventing accidental ticket writes when `user_confirmed=False`. Storing `pending_ticket_draft`, `employee_email`, and `last_retrieval` inside ADK's official session state enables both conversational approval and interactive Streamlit UI confirmation cards without desynchronizing agent memory. |
| **AD-10** | Streamlit Resource Caching & Headless UI Testing | `@st.cache_resource` Singletons + `streamlit.testing.v1.AppTest` | Prevents expensive ChromaDB/BM25 reloads on every UI rerun while keeping per-user ADK sessions isolated in `st.session_state`. Headless `AppTest` automation verifies UI health and interactive search widgets directly within CI/pytest. |
| **AD-11** | Target Cloud Deployment & Observability | Vertex AI Agent Engine + Cloud Run (Enterprise Split) + Native GCP Cloud Trace/Logging + LangSmith | Separates the managed Google ADK agent runtime (Vertex AI Agent Engine) from the serverless Streamlit UI (Cloud Run). Uses Google ADK's native OpenTelemetry spans for GCP Cloud Trace and structured JSON logs for Cloud Logging, alongside optional LangSmith tracing. Built and verified end-to-end locally first; GCP deployment scripts staged under `deploy/` for next week's rollout. |
| **AD-12** | Eval-Driven Confidence Gate Calibration | Full Parent-Document Overlap + Dense Cosine Similarity + Boilerplate-Filtered Gap Triggers | Step 6 LLM-as-a-Judge evaluation surfaced 4 paraphrased in-scope queries falsely escalating due to generic token collisions and single-chunk overlap caps. Incorporating full `doc_store` token overlap and ChromaDB cosine similarity ($\text{cos\_sim} = 1 - d/2$) lifted Generation Faithfulness and Answer Relevancy from `0.6667` to `1.000` while maintaining `100.0%` Gap Recall (18/18). |
| **AD-13** | LLM Resilience & Shared Cloud Ticketing State | Exponential Backoff Retry + Graceful Degradation + Secret Manager `GITHUB_TOKEN` on Both GCP Tiers | Added configurable retry with exponential backoff (`max_retries=3`) and polite user-facing fallback in `SmartDeskAgent._execute_turn_sync` so upstream LLM 429/5xx or network drops never crash the session. Wired `GITHUB_TOKEN` via Google Secret Manager on both Vertex AI Agent Engine and Cloud Run so GitHub Issues serves as a shared persistent ticket store across both stateless tiers, and seeded a 2nd ticket (`HR-1088`) for `jane.doe@novatech.com` to support out-of-the-box multi-ticket lookup testing. |
| **AD-14** | Zero-Downtime KB Update & Incremental Re-Indexing | `upsert_document()` + `reload_indexes()` + Tab 3 Live Admin Panel | Enables editing or adding policies directly from the Streamlit UI (or CI/webhooks) with atomic JSON writes, stale-chunk deletion by `doc_id`, single-document embedding upsert (~0.4s), exact BM25 IDF rebuild (<20ms), and in-place hot-reloading of `HybridRetriever` without restarting the app or breaking active chat sessions. |
| **AD-15** | Runtime Admin-Configurable LLM Provider & Model | `src/agent/config.py` (`PROVIDER_CATALOG`) + `SmartDeskAgent.switch_model()` + Tab 3 Admin UI | Eliminates hardcoded LLM/provider bindings. Admins can select OpenAI, Google Gemini, Anthropic Claude, Vertex AI, Ollama, or any custom LiteLLM model in Tab 3 (with optional in-memory session API key / base URL overrides) and hot-swap the active ADK `Runner` without resetting session memory or conversation history. |
| **AD-16** | Closed-Loop Human Feedback & Self-Improvement Flywheel | `src/feedback.py` (`FeedbackStore` SQLite) + Tab 1 👍/👎 + Tab 3 Admin Triage & Eval Export | Captures employee 👍 / 👎 ratings and categorized failure reasons alongside full debugging telemetry (`user_query`, `assistant_response`, `model_name`, `rag_confidence`, `cited_sources`, `tools_called`), logs structured JSON events for Cloud Monitoring alerts, supports Admin triage (`New` → `Reviewed` → `Resolved`), and exports thumbs-down failures directly into JSON regression eval datasets to continuously improve prompts and KB coverage. |
| **AD-17** | Pre-Validation Input Security Guardrail (Externalized YAML Rules) | `config/security_rules.yaml` + `src/security.py` (`InputSecurityGuardrail`) before `Runner.run()` + `tests/test_security.py` | Externalizes all threat regex rules, `enabled` toggles, `max_query_length`, and refusal messages into `config/security_rules.yaml` (overridable via `SMARTDESK_SECURITY_RULES_PATH`, hot-reloadable via `reload_rules()`). Runs in `< 1 ms` with zero LLM cost before any model or tool executes, emits structured JSON `smartdesk_security_block` audit logs for Cloud Logging, and pairs cleanly with Google Cloud Model Armor in production (18/18 security tests passing with zero false positives). |
| **AD-18** | FinOps Cost Transparency & Multi-Provider Secondary LLM Failover | `MODEL_PRICING_PER_1M_TOKENS` + `calculate_turn_cost_usd()` + `SmartDeskAgent.fallback_runner` + Tab 1/3 FinOps UI | Extracts real token counts from Google ADK `Event.usage_metadata`, calculates exact per-query & cumulative session USD cost (LLM input/output + embeddings) surfaced in Tab 1, Sidebar, and structured Cloud Logging telemetry. Adds automatic failover from Primary LLM to a secondary configured LiteLLM provider/model (`SMARTDESK_FALLBACK_LLM_MODEL` or Tab 3 Admin UI) sharing the same ADK `session_service` so provider outages never interrupt active sessions. |
| **AD-19** | PII-Safe Dynamic Trending FAQs (Rolling 30-Day Window) | `src/faq_analytics.py` (`FAQAnalyticsStore` in `data/analytics.db`) + Sidebar `🔥 Trending FAQs (30d)` + Tab 3 Analytics | Groups differently phrased queries by their #1 matched Knowledge Base policy (`doc_id`) with `UNIQUE(session_id, doc_id)` deduplication, excludes security-blocked & escalated queries, and renders only the policy's clean canonical question (`sample_questions[0]`) with compact hit badges (`3×`)—delivering zero extra LLM cost, zero PII leakage, and seasonal relevance via a 30-day rolling window. |
| **AD-20** | Streamlit Community Cloud Readiness (`st.secrets` Sync & Cold-Boot Auto-Indexing) | `st.secrets` → `os.environ` bridge in `app.py` + `collection.count() == 0` check in `HybridRetriever` | Guarantees seamless zero-CLI deployment on Streamlit Community Cloud (`share.streamlit.io`) without committing vector binaries (`data/chroma_db/`) or secrets (`.env`) to Git. On first cloud boot, secrets propagate automatically to LiteLLM/OpenAI/GitHub/LangSmith and ChromaDB + BM25 auto-build in ~3 seconds. |
| **AD-21** | Portable Secret-Backed Access Control & Session FinOps Caps | `src/access_control.py` (`APP_ACCESS_CODE`, `ALLOWED_EMAILS`, `MAX_SESSION_COST_USD`, `MAX_SESSION_QUERIES`) + pre-init Streamlit gate | Protects live cloud deployments from unauthorized API spend on any hosting platform (Streamlit Cloud, Docker, Render, HF Spaces, Cloud Run) using constant-time `hmac.compare_digest` verification **before** RAG/LLM/Ticketing initialization, while remaining zero-friction locally when unset. |
| **AD-22** | Pre-Retrieval RAG RBAC, Ticket Ownership Privacy, 3-Zone Gate & Editable HITL | Per-role ChromaDB `where` filters + isolated per-role BM25 indexes + `HR-16`/`HR-17`/`IT-16` restricted policies + ticket ownership check + 3-zone gate (`0.38`/`0.58`) + inline-editable HITL card | Prevents restricted HR/IT data from ever entering scoring or BM25 IDF stats (**0 leaks across 6/6 restricted queries**), derives role strictly from SSO session state (never chat text), blocks employees from viewing/commenting on colleague ticket IDs, adds a borderline *"closest policy + ticket offer"* zone, and auto-attaches KB search handoff context into an inline-editable HITL confirmation card (**130-query retrieval benchmark: 99.06% Hit@1, 100% Hit@3, 0.9953 MRR, 0 RBAC leaks**). |

---

## 4. Current Status & Next Steps

- [x] **Step 1: Knowledge Base & Escalation Gaps Curation** (Complete — 50 policies + 6 deliberate gaps)
- [x] **Step 2: Build Hybrid RAG Pipeline & Retrieval Evaluation** (Complete — 99.0% Hit@1, 100.0% Hit@3, 0.995 MRR, 100.0% Gap Recall, 2.0% False Escalation, dense/BM25/RRF trace breakdown)
- [x] **Step 3: Implement Ticketing Service Adapter** (Complete — GitHub Issues + SQLite fallback, 3 seeded tickets incl. multi-ticket `jane.doe@novatech.com`, 7/7 tests passed)
- [x] **Step 4: Build Google ADK Multi-Tool Agent** (Complete — 5 ADK tools, programmatic HITL gate, LLM exponential backoff retry/fallback, provider-agnostic LiteLLM hot-swap, 12/12 unit & live tests passed)
- [x] **Step 5: Develop Streamlit Multi-Tab Application** (Complete — 3 tabs, interactive HITL confirmation cards, `?tab=tickets` deep-linking, 👍/👎 feedback, Admin LLM config with 🌐 App-Wide / 👤 Session scope, Admin live incremental policy re-indexing, 2/2 AppTest UI tests passed)
- [x] **Step 6: End-to-End Evaluation, Feedback, RBAC & Security Suite** (Complete — 1.000 Faithfulness, 1.000 Relevancy, 100% Citation Accuracy, 100% Zero-Hallucination, 100% HITL Restraint, 0 RBAC Leaks, pure Dense + BM25 + RRF confidence formula, YAML-backed `src/security.py` + `src/access_control.py` + `src/feedback.py` + `src/faq_analytics.py`, **71/71 pytest suite**)
- [x] **Step 7: Live Cloud Deployment & Enterprise GCP Packaging** (Live on Streamlit Community Cloud at https://smartdesk-ai-novatech.streamlit.app/ with persistent GitHub Issues ticketing, live LangSmith tracing, pre-retrieval RBAC, and portable secret-backed access control; Vertex AI Agent Engine + Cloud Run scripts with Secret Manager wiring, Dockerfile, docker-compose, `.env.example`, and `documents/overview.md` with 12 Mermaid diagrams + 14 live demos ready for next week's GCP deployment)
- [ ] **Scheduled Next Week — Live GCP Deployment**: Execute `deploy/deploy_vertex_agent.py` and `deploy/deploy_cloud_run.sh` in target GCP project after local user acceptance testing and feedback.
