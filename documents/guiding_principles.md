# SmartDesk AI — Architectural Guiding Principles

This document defines the seven foundational engineering principles that guide the design, implementation, and evolution of **SmartDesk AI** as a portable, resilient, transparent, thoroughly tested, and secure enterprise AI platform.

---

## 1. Abstraction & Portability
**Principle:** *Code once and plug into any ecosystem without changing core business logic.*

- **Modular & Reusable Architecture:** Presentation (`app.py`), Agent Orchestration (`src/agent/`), Hybrid Retrieval (`src/rag/`), Ticketing (`src/ticketing/`), Feedback (`src/feedback.py`), Security (`src/security.py`), and Observability (`src/observability.py`) are strictly decoupled behind clean interfaces.
- **LLM & Model Agnostic:** Powered by Google ADK + `LiteLlm` and a dynamic provider registry (`src/agent/config.py`), allowing hot-swapping across OpenAI, Google Gemini, Anthropic Claude, Vertex AI, or Ollama via configuration or Admin UI with zero code changes.
- **Hosting Platform Agnostic:** Runs identically across local Python, Docker (`Dockerfile` / `docker-compose.yml`), Google Cloud Run, Vertex AI Agent Engine, or any container-compatible cloud (AWS ECS, Azure Container Apps, Kubernetes).
- **Pluggable Integrations & Observability:** External ticketing (GitHub Issues, SQLite, or future Jira/ServiceNow adapters) and observability sinks plug in behind facade interfaces without altering agent workflows.

---

## 2. Observability (Multi-Platform & Reusable)
**Principle:** *Full end-to-end analysis capability through a single reusable instrumentation layer that works across multiple observability platforms.*

- **Full Operational Visibility:** Tracks every turn's latency, tools invoked, retrieval confidence, escalation decisions, security blocks, and user 👍 / 👎 feedback.
- **Provider-Agnostic Instrumentation (`src/observability.py`):** Exposes reusable telemetry hooks (`log_turn_telemetry`, `configure_gcp_observability`, `@traceable`) that seamlessly feed **LangSmith**, **GCP Cloud Trace / Cloud Logging**, or any third-party observability platform simultaneously via environment flags.
- **Closed-Loop Debugging:** Combines runtime traces with Tab 1's inline **Tool Execution Trace Inspector** and Tab 3's **User Feedback & Debugging Report** (CSV + regression eval JSON export) for rapid root-cause analysis.

---

## 3. OpenTelemetry (Vendor-Neutral Telemetry Standard)
**Principle:** *Adopt OpenTelemetry (OTel) as the standard protocol for distributed tracing and metrics.*

- **Native Span Instrumentation:** Leverages Google ADK's native OpenTelemetry spans to capture complete turn waterfalls (user intake → LLM planning → RAG retrieval / ticketing tools → LLM synthesis).
- **Zero Telemetry Lock-In:** Exports standard OTel spans via pluggable processors (`CloudTraceSpanExporter` for **GCP Cloud Trace**, or any OTLP exporter for Datadog, Jaeger, Grafana Tempo, Honeycomb, or New Relic) without rewriting application code.
- **Structured Log Correlation:** Emits JSON telemetry records (`session_id`, `model`, `tools_called`, `latency_ms`) designed to correlate cleanly with distributed trace IDs in Cloud Logging and Cloud Monitoring.

---

## 4. Transparency (Explainability, Cost & Price Tracking)
**Principle:** *Every answer and automated action must be explainable, auditable, and cost-transparent.*

- **Decision & Retrieval Transparency:** Surfaces exact verified policy citations (`[Source: IT-02]`), per-engine retrieval scores (`dense_cosine_score`, `sparse_bm25_score`, `rrf_score` / `rrf_match_pct`), calibrated confidence scores, and expandable tool argument/output traces on every turn.
- **Human-in-the-Loop (HITL) Visibility:** Never performs silent write actions; displays a clear preview card with SLA guidance and requires explicit user confirmation before creating tickets.
- **Query & Task Cost / Price Tracking (FinOps):** Tracks token consumption (prompt tokens, completion tokens, embedding tokens) and calculates the **estimated cost and price of each query/task** based on the active provider/model pricing table—enabling per-session cost visibility, model cost-vs-quality comparisons (e.g., `gpt-4o` vs. `gpt-4o-mini` vs. `gemini-2.5-flash`), and enterprise FinOps budget reporting.

---

## 5. LLM Resilience (Multi-Provider Failover)
**Principle:** *No single LLM provider outage or rate limit should take down employee operations.*

- **Transient Fault Recovery:** Wraps LLM turns in configurable exponential-backoff retry logic (`max_retries`, `retry_base_delay`) to recover automatically from transient HTTP 429 rate limits, 5xx errors, or brief network drops.
- **Automatic Fallback to Secondary Configured LLM:** Supports configuring a **Primary LLM** (e.g., `openai/gpt-4o`) and a **Secondary Fallback LLM** (e.g., `gemini/gemini-2.5-flash` or `anthropic/claude-3-7-sonnet`). If the primary provider service or model is unavailable or exhausts retries, the orchestrator automatically fails over to the secondary configured LLM seamlessly without interrupting the user's session.
- **Graceful Degradation:** If all configured LLM providers are unreachable, returns a polite, actionable fallback response (with helpdesk escalation contacts and Ticket Dashboard access) rather than crashing the application.

---

## 6. Security (Defense-in-Depth Injection Protection)
**Principle:** *Block adversarial inputs before they reach the LLM or backend systems using both code-level checks and enterprise AI security gateways.*

- **Fast YAML-Driven Python Pre-Validation (`src/security.py` + `config/security_rules.yaml`):** Loads and pre-compiles externalized YAML threat rules once at startup (overridable via `SMARTDESK_SECURITY_RULES_PATH`, with `enabled` toggles and `reload_rules()` hot-reload) and runs synchronously (`< 1 ms`, **zero LLM/API cost**) before every turn to detect and block:
  - Prompt injections and instruction overrides (*"ignore previous instructions"*, *"reveal system prompt"*)
  - HITL bypass probes (`user_confirmed=True`, *"skip confirmation and submit ticket"*)
  - Jailbreak / persona hijacking (*"DAN mode"*, *"developer mode enabled"*)
  - Secret and environment variable exfiltration (`OPENAI_API_KEY`, `GITHUB_TOKEN`, `.env`)
  - SQL, XSS, and shell injection payloads (`DROP TABLE`, `UNION SELECT`, `<script>`, `; rm -rf`) and oversized abuse inputs
- **Enterprise AI Security Gateway (Model Armor / Equivalent):** In cloud production deployments (GCP Vertex AI Agent Engine + Cloud Run), pairs in-code Python checks with **Google Cloud Model Armor** (or comparable AI firewall / DLP products) for ML-based prompt injection detection, jailbreak defense, PII/sensitive-data redaction, and malicious URL filtering.
- **Defense-in-Depth & Auditability:** Backed by 100% parameterized SQLite queries, Secret Manager credential injection, keyless Workload Identity Federation (WIF), programmatic HITL write guardrails, and structured JSON security audit events (`smartdesk_security_block`) streamed to Cloud Logging / SIEM alerts.

---

## 7. Test Every Function (Multi-Layer Verification & Quality Gates)
**Principle:** *Every core function, tool, guardrail, failover path, and UI workflow must have repeatable automated tests before shipping.*

- **Unit & Contract Testing:** Every operational function is verified in isolation with deterministic fixtures—ticketing CRUD & failover (`tests/test_ticketing.py`), ADK tools, HITL blocking, retry/fallback, secondary LLM failover, dynamic model registry & FinOps cost math (`tests/test_agent.py`), and feedback triage/export + incremental KB hot-reload (`tests/test_e2e_integration.py`).
- **Security & Negative Testing:** Dedicated adversarial suite (`tests/test_security.py`) verifies prompt injection, jailbreak, HITL bypass, secret exfiltration, SQL/XSS blocking with **0 LLM calls**, alongside zero false positives on legitimate IT/HR queries.
- **Headless UI Testing:** Streamlit's `AppTest` framework (`tests/test_ui.py`) verifies multi-tab rendering, deep-links, and interactive Hybrid Search execution directly inside `pytest`.
- **Quantitative AI Evaluations (CI Quality Gates):** Retrieval accuracy (`tests/eval_retrieval.py` — 118 queries: Hit@1, Hit@3, MRR, Gap Recall) and LLM-as-a-Judge generation quality (`tests/eval_generation.py` — 16 queries: Faithfulness, Answer Relevancy, Citation Accuracy, HITL Restraint) guard against silent quality regressions when prompts, models, or policies change.

---

## Summary Alignment Matrix (All 7 Principles Implemented in Code)

| # | Guiding Principle | Implemented Foundation in SmartDesk AI | Enterprise Cloud Extension Path |
| :--- | :--- | :--- | :--- |
| **1** | **Abstraction** | ✅ Modular packages, LiteLLM provider registry (`src/agent/config.py`), `TicketingService` facade, portable `src/access_control.py`, live Streamlit Cloud + Docker + GCP split scripts | Swap Jira/ServiceNow, Cloud SQL/Firestore, or any cloud host via config only |
| **2** | **Observability** | ✅ `src/observability.py` (GCP Cloud Trace/Logging + live **LangSmith**) + Tab 1/3 traces, 30d Trending FAQs & 👍/👎 feedback loop | Plug in Datadog, Arize, Helicone, or BigQuery sinks via same telemetry interface |
| **3** | **OpenTelemetry** | ✅ Native Google ADK OTel spans + `CloudTraceSpanExporter` | Standard OTLP exporter to any enterprise APM / tracing backend |
| **4** | **Transparency & Cost** | ✅ Full citations, Dense/BM25/RRF scores, HITL previews, **live per-query & session token/USD cost calculator** (`calculate_turn_cost_usd`) + optional session FinOps budget caps (`MAX_SESSION_COST_USD` / `MAX_SESSION_QUERIES`) | BigQuery FinOps cost dashboard across teams/models |
| **5** | **LLM Resilience** | ✅ Exponential-backoff retry + **automatic hot-failover to secondary configured LiteLLM provider/model** (`fallback_runner`, configurable in Tab 3 & `.env`) + graceful degradation | Multi-region LLM gateway routing |
| **6** | **Security (Injection, RBAC & Access)** | ✅ `src/security.py` + `config/security_rules.yaml` (`< 1 ms`, 18/18 tests) + **pre-retrieval RBAC** (per-role ChromaDB & BM25, 0 leaks) + **ticket ownership privacy** + `src/access_control.py` (`APP_ACCESS_CODE`/`ALLOWED_EMAILS` gate before init) + off-topic & HITL guardrails | Pair with **Google Cloud Model Armor** + GCP IAP SSO group claims at Cloud Run ingress |
| **7** | **Test Every Function** | ✅ **70 / 70** automated pytest tests across RBAC/privacy, access control, ticketing, ADK tools, failover, FinOps cost, YAML security, off-topic refusal, live re-index, feedback, Trending FAQs & headless UI + **146** automated RAG/RBAC/LLM eval queries | Enforce full pytest + retrieval/RBAC/generation regression gates on every GitHub Actions PR |
