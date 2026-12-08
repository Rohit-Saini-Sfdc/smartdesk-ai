"""
SmartDesk AI — Enterprise IT & HR Operations Conversational Web Application.
Multi-tab Streamlit interface powered by Google ADK (GPT-4o via LiteLLM),
Hybrid RAG (ChromaDB + BM25 + RRF), and Dual-Backend Ticketing (GitHub Issues + SQLite).
"""

import json
import os
import uuid
from pathlib import Path
from typing import Any, Dict, List
from urllib.parse import urlsplit

import streamlit as st
from dotenv import load_dotenv

from src.access_control import (
    check_session_budget,
    get_access_control_status,
    is_access_gate_enabled,
    verify_access,
)
from src.agent import (
    FALLBACK_MODEL_PRESETS,
    PROVIDER_CATALOG,
    SmartDeskAgent,
    SmartDeskResponse,
    get_default_fallback_model,
    get_default_provider_and_model,
    get_provider_credential_status,
    is_langsmith_enabled,
    list_providers,
    parse_provider_and_model,
    resolve_model_string,
)
from src.faq_analytics import FAQAnalyticsStore
from src.feedback import (
    FEEDBACK_ISSUE_CATEGORIES,
    FEEDBACK_STATUSES,
    FeedbackStore,
)
from src.observability import get_observability_status
from src.rag.hybrid_retriever import HybridRetriever
from src.rag.indexer import ROLE_LABELS, VALID_ROLES, normalize_allowed_roles, normalize_user_role
from src.ticketing.models import TicketPriority, TicketStatus
from src.ticketing.service import TicketingService

load_dotenv()

# Sync Streamlit Community Cloud st.secrets into os.environ (supporting both top-level
# keys and one-level nested TOML sections) so LiteLLM, ADK, OpenAI embeddings,
# GitHub ticketing, and LangSmith pick them up seamlessly.
def _sync_streamlit_secrets_to_env() -> None:
    try:
        for _sec_key, _sec_val in st.secrets.items():
            if isinstance(_sec_val, (str, int, float, bool)):
                val_str = str(_sec_val).strip()
                if val_str and not os.environ.get(_sec_key):
                    os.environ[_sec_key] = val_str
            elif hasattr(_sec_val, "items"):
                for _sub_key, _sub_val in _sec_val.items():
                    if isinstance(_sub_val, (str, int, float, bool)):
                        val_str = str(_sub_val).strip()
                        if val_str and not os.environ.get(_sub_key):
                            os.environ[_sub_key] = val_str
    except Exception:
        pass


def _sync_app_base_url() -> None:
    """Auto-detect the live public app origin (e.g. https://smartdesk-ai-novatech.streamlit.app)."""
    if os.environ.get("APP_BASE_URL", "").strip():
        return
    try:
        ctx_url = getattr(st.context, "url", None)
        if ctx_url:
            parsed = urlsplit(str(ctx_url))
            if parsed.scheme in ("http", "https") and parsed.netloc:
                os.environ["APP_BASE_URL"] = f"{parsed.scheme}://{parsed.netloc}"
    except Exception:
        pass


_sync_streamlit_secrets_to_env()
_sync_app_base_url()

BASE_DIR = Path(__file__).resolve().parent
KB_PATH = BASE_DIR / "data" / "knowledge_base" / "kb_entries.json"
GAPS_PATH = BASE_DIR / "data" / "knowledge_base" / "deliberate_gaps.json"
EVAL_REPORT_PATH = BASE_DIR / "data" / "retrieval_eval_report.json"
GEN_EVAL_REPORT_PATH = BASE_DIR / "data" / "generation_eval_report.json"

# =============================================================================
# Page Configuration & Enterprise Styling
# =============================================================================

st.set_page_config(
    page_title="SmartDesk AI | NovaTech IT & HR Operations",
    page_icon="🛡️",
    layout="wide",
    initial_sidebar_state="expanded",
)

CUSTOM_CSS = """
<style>
    .block-container {
        padding-top: 1.5rem;
        padding-bottom: 2rem;
    }
    .brand-header {
        background: linear-gradient(135deg, #0F172A 0%, #1E3A8A 60%, #2563EB 100%);
        color: #FFFFFF;
        padding: 1.25rem 1.5rem;
        border-radius: 12px;
        margin-bottom: 1.25rem;
        box-shadow: 0 4px 14px rgba(15, 23, 42, 0.12);
    }
    .brand-header h1 {
        margin: 0;
        font-size: 1.65rem;
        font-weight: 700;
        letter-spacing: -0.02em;
        color: #FFFFFF;
    }
    .brand-header p {
        margin: 0.35rem 0 0 0;
        font-size: 0.92rem;
        color: #DBEAFE;
    }
    .citation-pill {
        display: inline-block;
        background-color: #EFF6FF;
        color: #1D4ED8;
        border: 1px solid #BFDBFE;
        border-radius: 999px;
        padding: 0.2rem 0.65rem;
        font-size: 0.78rem;
        font-weight: 600;
        margin-right: 0.4rem;
        margin-top: 0.35rem;
    }
    .status-pill {
        display: inline-block;
        padding: 0.18rem 0.6rem;
        border-radius: 999px;
        font-size: 0.76rem;
        font-weight: 600;
    }
    .status-open { background: #DBEAFE; color: #1E40AF; }
    .status-in-progress { background: #FEF3C7; color: #92400E; }
    .status-resolved { background: #D1FAE5; color: #065F46; }
    .status-closed { background: #E2E8F0; color: #334155; }
    .prio-critical { background: #FEE2E2; color: #991B1B; }
    .prio-high { background: #FFEDD5; color: #9A3412; }
    .prio-medium { background: #E0F2FE; color: #075985; }
    .prio-low { background: #F1F5F9; color: #475569; }
    .hitl-card {
        background: #FFFBEB;
        border: 1.5px solid #F59E0B;
        border-radius: 10px;
        padding: 1rem 1.2rem;
        margin: 0.75rem 0 1rem 0;
    }
    .hitl-card h4 {
        margin: 0 0 0.5rem 0;
        color: #92400E;
    }
    .ticket-success-card {
        background: #ECFDF5;
        border: 1.5px solid #10B981;
        border-radius: 10px;
        padding: 0.9rem 1.15rem;
        margin-top: 0.6rem;
    }
    .meta-caption {
        font-size: 0.78rem;
        color: #64748B;
        margin-top: 0.25rem;
    }
</style>
"""
st.markdown(CUSTOM_CSS, unsafe_allow_html=True)


# =============================================================================
# Cached Core Services & Static Data Loaders
# =============================================================================

@st.cache_resource(show_spinner="Initializing Hybrid RAG Retriever (ChromaDB + BM25)...")
def _cached_retriever(schema_version: str) -> HybridRetriever:
    return HybridRetriever()


def get_retriever() -> HybridRetriever:
    return _cached_retriever("v5_weak_signal_15")


@st.cache_resource(show_spinner="Connecting Ticketing Service...")
def _cached_ticketing_service(config_fingerprint: str) -> TicketingService:
    return TicketingService()


def get_ticketing_service() -> TicketingService:
    fingerprint = "|".join([
        "v2",
        "1" if os.environ.get("GITHUB_TOKEN", "").strip() else "0",
        os.environ.get("GITHUB_REPO_OWNER", "").strip(),
        os.environ.get("GITHUB_REPO_NAME", "").strip(),
    ])
    return _cached_ticketing_service(fingerprint)


@st.cache_resource
def get_feedback_store() -> FeedbackStore:
    return FeedbackStore()


@st.cache_resource
def get_faq_analytics() -> FAQAnalyticsStore:
    return FAQAnalyticsStore()


@st.cache_resource
def get_global_llm_config() -> Dict[str, Any]:
    """
    Application-wide runtime LLM configuration shared across all browser sessions
    within this server process (kept strictly in RAM; never writes API keys to disk).
    """
    def_prov, def_model = get_default_provider_and_model()
    return {
        "provider": def_prov,
        "model_name": resolve_model_string(def_prov, def_model),
        "api_key": "",
        "api_base": "",
        "fallback_model_name": get_default_fallback_model() or "",
        "fallback_api_key": "",
        "version": 0,
    }


@st.cache_data
def load_kb_entries() -> List[Dict[str, Any]]:
    if KB_PATH.exists():
        with open(KB_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    return []


@st.cache_data
def load_deliberate_gaps() -> List[Dict[str, Any]]:
    if GAPS_PATH.exists():
        with open(GAPS_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    return []


@st.cache_data
def load_eval_report() -> Dict[str, Any]:
    if EVAL_REPORT_PATH.exists():
        with open(EVAL_REPORT_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}


@st.cache_data
def load_gen_eval_report() -> Dict[str, Any]:
    if GEN_EVAL_REPORT_PATH.exists():
        with open(GEN_EVAL_REPORT_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}


# =============================================================================
# Session State Initialization
# =============================================================================

def init_session_state() -> None:
    global_cfg = get_global_llm_config()

    if "session_id" not in st.session_state:
        st.session_state.session_id = f"web_{uuid.uuid4().hex[:10]}"

    if "llm_scope" not in st.session_state:
        st.session_state.llm_scope = "global"
        st.session_state.synced_global_llm_version = global_cfg["version"]
        st.session_state.llm_provider = global_cfg["provider"]
        st.session_state.llm_session_api_key = ""
        st.session_state.llm_api_base = ""
        st.session_state.llm_fallback_model = global_cfg.get("fallback_model_name", "")
        st.session_state.llm_fallback_api_key = ""

    if "session_total_tokens" not in st.session_state:
        st.session_state.session_total_tokens = 0
        st.session_state.session_total_cost_usd = 0.0
        st.session_state.session_query_count = 0

    if "agent" not in st.session_state:
        agent = SmartDeskAgent(
            retriever=get_retriever(),
            ticketing=get_ticketing_service(),
            model_name=global_cfg["model_name"],
            api_key=global_cfg["api_key"] or None,
            api_base=global_cfg["api_base"] or None,
            fallback_model_name=global_cfg.get("fallback_model_name") or None,
            fallback_api_key=global_cfg.get("fallback_api_key") or None,
        )
        agent.create_session(session_id=st.session_state.session_id)
        st.session_state.agent = agent
    elif (
        st.session_state.llm_scope == "global"
        and st.session_state.synced_global_llm_version != global_cfg["version"]
    ):
        # Automatically sync this user's agent to the latest App-Wide Admin LLM config
        st.session_state.agent.switch_model(
            model_name=global_cfg["model_name"],
            api_key=global_cfg["api_key"] or None,
            api_base=global_cfg["api_base"] or None,
            fallback_model_name=global_cfg.get("fallback_model_name") or None,
            fallback_api_key=global_cfg.get("fallback_api_key") or None,
        )
        st.session_state.llm_provider = global_cfg["provider"]
        st.session_state.llm_fallback_model = global_cfg.get("fallback_model_name", "")
        st.session_state.synced_global_llm_version = global_cfg["version"]

    if "messages" not in st.session_state:
        st.session_state.messages = [
            {
                "role": "assistant",
                "content": (
                    "Hello! I'm **SmartDesk AI**, NovaTech Solutions' IT & HR Operations Assistant. "
                    "I can help you with:\n\n"
                    "- **Instant Policy Answers**: VPN, MFA, PTO, sick leave, WFH rules, expenses, onboarding, and payroll.\n"
                    "- **Support Ticket Creation**: Escalating hardware, facilities, security, or complex requests with your explicit confirmation.\n"
                    "- **Live Ticket Tracking**: Checking updates and technician notes on your existing tickets.\n\n"
                    "How can I help you today?"
                ),
                "sources": [],
                "tool_calls": [],
                "confidence": None,
                "latency_ms": None,
                "created_ticket": None,
            }
        ]

    if "queued_prompt" not in st.session_state:
        st.session_state.queued_prompt = None

    if "sidebar_email" not in st.session_state:
        st.session_state.sidebar_email = st.session_state.get("authenticated_email", "")
        if st.session_state.sidebar_email:
            st.session_state.agent.set_employee_email(
                email=st.session_state.sidebar_email,
                session_id=st.session_state.session_id,
            )

    if "user_role" not in st.session_state:
        st.session_state.user_role = "employee"
        st.session_state.agent.set_user_role(
            role="employee",
            session_id=st.session_state.session_id,
        )


def append_agent_response(resp: SmartDeskResponse, user_query: str = "") -> None:
    agent: SmartDeskAgent = st.session_state.agent
    st.session_state.session_total_tokens = st.session_state.get("session_total_tokens", 0) + resp.total_tokens
    st.session_state.session_total_cost_usd = round(
        st.session_state.get("session_total_cost_usd", 0.0) + resp.estimated_cost_usd, 6
    )

    # Record verified, non-escalated, non-blocked, non-restricted RAG hit for Dynamic Trending FAQs (PII-safe & RBAC-safe)
    was_security_blocked = any(tc.get("name") == "input_security_guardrail" for tc in resp.tool_calls)
    if (not was_security_blocked) and (not resp.escalation_needed) and (not resp.restricted_access_blocked) and resp.sources:
        top_src = resp.sources[0]
        top_doc_id = top_src.get("doc_id", "")
        parent_doc = get_retriever().doc_store.get(top_doc_id) or {}
        doc_allowed_roles = normalize_allowed_roles(parent_doc.get("allowed_roles"))
        if "employee" in doc_allowed_roles:
            sample_qs = parent_doc.get("sample_questions") or []
            canonical_q = sample_qs[0] if sample_qs else top_src.get("title", "")
            get_faq_analytics().record_policy_hit(
                session_id=resp.session_id,
                doc_id=top_doc_id,
                domain=top_src.get("domain", "General"),
                title=top_src.get("title", top_doc_id),
                canonical_question=canonical_q,
            )

    st.session_state.messages.append(
        {
            "role": "assistant",
            "content": resp.text,
            "user_query": user_query,
            "model_name": resp.model_used or agent.model_name,
            "used_fallback_llm": resp.used_fallback_llm,
            "input_tokens": resp.input_tokens,
            "output_tokens": resp.output_tokens,
            "total_tokens": resp.total_tokens,
            "estimated_cost_usd": resp.estimated_cost_usd,
            "sources": resp.sources,
            "tool_calls": resp.tool_calls,
            "confidence": resp.confidence,
            "confidence_zone": resp.confidence_zone,
            "user_role": resp.user_role,
            "restricted_access_blocked": resp.restricted_access_blocked,
            "blocked_doc_ids": resp.blocked_doc_ids,
            "blocked_doc_titles": resp.blocked_doc_titles,
            "latency_ms": resp.latency_ms,
            "created_ticket": resp.created_ticket,
            "escalation_needed": resp.escalation_needed,
            "feedback_given": None,
            "show_down_form": False,
        }
    )
    if resp.employee_email and not st.session_state.sidebar_email:
        st.session_state.sidebar_email = resp.employee_email


def handle_user_message(prompt_text: str) -> None:
    prompt_clean = prompt_text.strip()
    if not prompt_clean:
        return
    st.session_state.messages.append({"role": "user", "content": prompt_clean})

    budget_ok, budget_reason = check_session_budget(
        session_cost_usd=st.session_state.get("session_total_cost_usd", 0.0),
        session_queries=st.session_state.get("session_query_count", 0),
    )
    if not budget_ok:
        st.session_state.messages.append(
            {
                "role": "assistant",
                "content": f"💰 **Session Usage Limit Reached**\n\n{budget_reason}",
                "sources": [],
                "tool_calls": [],
                "confidence": None,
                "latency_ms": 0.0,
                "model_name": None,
                "used_fallback_llm": False,
                "input_tokens": 0,
                "output_tokens": 0,
                "total_tokens": 0,
                "estimated_cost_usd": 0.0,
                "created_ticket": None,
                "escalation_needed": False,
                "feedback_given": None,
                "show_down_form": False,
            }
        )
        return

    st.session_state.session_query_count = st.session_state.get("session_query_count", 0) + 1
    agent: SmartDeskAgent = st.session_state.agent
    with st.spinner("SmartDesk AI is thinking..."):
        resp = agent.chat(
            message=prompt_clean,
            session_id=st.session_state.session_id,
            employee_email=st.session_state.sidebar_email,
        )
    append_agent_response(resp, user_query=prompt_clean)


def render_status_pill(status: str) -> str:
    low = status.lower()
    if "progress" in low:
        cls = "status-in-progress"
    elif "resolv" in low:
        cls = "status-resolved"
    elif "clos" in low:
        cls = "status-closed"
    else:
        cls = "status-open"
    return f'<span class="status-pill {cls}">{status}</span>'


def render_priority_pill(priority: str) -> str:
    low = priority.lower()
    if "crit" in low:
        cls = "prio-critical"
    elif "high" in low:
        cls = "prio-high"
    elif "low" in low:
        cls = "prio-low"
    else:
        cls = "prio-medium"
    return f'<span class="status-pill {cls}">{priority}</span>'


def render_access_gate_if_needed() -> None:
    """
    Portable access gate driven strictly by environment/platform secrets
    (APP_ACCESS_CODE and/or ALLOWED_EMAILS). Runs BEFORE RAG/LLM/Ticketing init
    so unauthenticated visitors incur zero API calls or token spend.
    """
    if not is_access_gate_enabled():
        return
    if st.session_state.get("access_granted", False):
        return

    ac_status = get_access_control_status()
    st.markdown(
        """
        <div class="brand-header">
            <h1>🔒 SmartDesk AI — Authorized Access Only</h1>
            <p>NovaTech Solutions IT & HR Operations Agent · Please verify your credentials to continue.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    _, center_col, _ = st.columns([1.2, 2.0, 1.2])
    with center_col:
        with st.form("smartdesk_access_gate_form", clear_on_submit=False):
            st.markdown("#### Sign In to SmartDesk AI")
            email_val = ""
            if ac_status["email_whitelist_enabled"]:
                email_val = st.text_input(
                    "Authorized Email",
                    placeholder="you@company.com",
                    help="Enter an email address whitelisted by the app administrator.",
                )
            code_val = ""
            if ac_status["code_required"]:
                code_val = st.text_input(
                    "Access Code",
                    type="password",
                    placeholder="Enter access code",
                    help="Provided by the app administrator via platform secrets.",
                )
            submitted = st.form_submit_button("🔓 Unlock SmartDesk AI", type="primary", use_container_width=True)
            if submitted:
                ok, err_msg = verify_access(access_code=code_val, email=email_val)
                if ok:
                    st.session_state.access_granted = True
                    if email_val.strip():
                        st.session_state.authenticated_email = email_val.strip().lower()
                    st.rerun()
                else:
                    st.error(err_msg)
        st.caption("Protected by portable secret-backed access control (zero hardcoded credentials).")
    st.stop()


# =============================================================================
# Initialize Application
# =============================================================================

render_access_gate_if_needed()
init_session_state()
retriever = get_retriever()
ticketing = get_ticketing_service()
feedback_store = get_feedback_store()
faq_analytics = get_faq_analytics()
agent: SmartDeskAgent = st.session_state.agent
kb_entries = load_kb_entries()
deliberate_gaps = load_deliberate_gaps()
eval_report = load_eval_report()
gen_eval_report = load_gen_eval_report()
obs_status = get_observability_status()


# =============================================================================
# Sidebar — Session Controls, Quick Prompts & System Telemetry
# =============================================================================

with st.sidebar:
    st.markdown("### 🛡️ SmartDesk AI")
    st.caption("NovaTech Solutions · IT & HR Operations")
    st.divider()

    # Employee identity / simulated SSO role & session memory
    st.markdown("#### 👤 Employee Session (Simulated SSO)")
    current_state = agent.get_session_state(session_id=st.session_state.session_id)
    remembered_email = current_state.get("employee_email", "")
    remembered_role = normalize_user_role(current_state.get("user_role", st.session_state.get("user_role", "employee")))

    role_options = list(VALID_ROLES)
    selected_role = st.selectbox(
        "SSO Role Profile",
        role_options,
        index=role_options.index(remembered_role) if remembered_role in role_options else 0,
        format_func=lambda r: ROLE_LABELS.get(r, r),
        help=(
            "Simulates verified SSO identity for Pre-Retrieval RAG RBAC & ticket privacy. "
            "Typing a role or someone else's email in chat NEVER elevates access."
        ),
        key="sidebar_sso_role",
    )
    if selected_role != remembered_role:
        st.session_state.user_role = selected_role
        agent.set_user_role(role=selected_role, session_id=st.session_state.session_id)

    email_input = st.text_input(
        "Corporate Email (optional)",
        value=st.session_state.sidebar_email or remembered_email,
        placeholder="jane.doe@novatech.com",
        help="Pre-set your email for session memory, or leave blank and share it naturally in chat.",
    )
    if email_input.strip().lower() != (remembered_email or "").lower():
        st.session_state.sidebar_email = email_input.strip().lower()
        if st.session_state.sidebar_email:
            agent.set_employee_email(
                email=st.session_state.sidebar_email,
                session_id=st.session_state.session_id,
            )

    if st.button("🔄 New Conversation", use_container_width=True):
        st.session_state.session_id = f"web_{uuid.uuid4().hex[:10]}"
        agent.create_session(
            session_id=st.session_state.session_id,
            employee_email=st.session_state.sidebar_email,
            user_role=st.session_state.get("user_role", "employee"),
        )
        st.session_state.messages = [st.session_state.messages[0]]
        st.rerun()

    st.divider()

    # Quick interactive demo prompts
    st.markdown("#### ⚡ Quick Demo Prompts")
    demo_prompts = [
        ("📘 PTO & Carryover Policy", "How many days of annual PTO do we get and how many can carry over?"),
        ("🔐 GlobalProtect VPN Setup", "How do I connect to the corporate VPN and what is the portal address?"),
        ("🔒 Salary Bands (RBAC Demo)", "What are the 2026 salary bands for a Senior Software Engineer?"),
        ("🚨 Hardware Gap (HITL Ticket)", "My laptop screen has been flickering nonstop since this morning and I can't work. My email is jane.doe@novatech.com."),
        ("🎫 Check My Tickets (Flow C)", "Can you check the status of my open support tickets? My email is jane.doe@novatech.com."),
    ]
    for label, prompt_text in demo_prompts:
        if st.button(label, use_container_width=True):
            st.session_state.queued_prompt = prompt_text
            st.rerun()

    st.divider()

    # Dynamic Trending FAQs (Rolling 30-Day Window, Grouped by Policy doc_id — PII-Safe)
    st.markdown("#### 🔥 Trending FAQs (30d)")
    trending_faqs = faq_analytics.get_trending_faqs(days=30, limit=4)
    if not trending_faqs:
        st.caption("Ask policy questions to see live trending FAQs appear here.")
    else:
        for faq in trending_faqs:
            short_title = faq["title"] if len(faq["title"]) <= 28 else faq["title"][:25].rstrip() + "..."
            btn_label = f"📘 {short_title} ({faq['hit_count']}×)"
            if st.button(
                btn_label,
                key=f"trending_faq_{faq['doc_id']}",
                help=f"[{faq['doc_id']} · {faq['domain']}] {faq['canonical_question']}",
                use_container_width=True,
            ):
                st.session_state.queued_prompt = faq["canonical_question"]
                st.rerun()

    st.divider()

    # System Telemetry & Health Indicators
    st.markdown("#### 📡 System Status")
    global_cfg = get_global_llm_config()
    active_provider, _ = parse_provider_and_model(agent.model_name)
    effective_key = (
        st.session_state.get("llm_session_api_key", "")
        if st.session_state.get("llm_scope") == "session"
        else global_cfg.get("api_key", "")
    )
    cred_status = get_provider_credential_status(
        active_provider,
        session_api_key=effective_key,
    )
    scope_badge = "👤 Session Override" if st.session_state.get("llm_scope") == "session" else "🌐 App-Wide"
    langsmith_active = obs_status.get("langsmith_enabled", False)
    gcp_trace_active = obs_status.get("gcp_cloud_trace_enabled", False)
    vertex_mode = bool(os.getenv("VERTEX_AGENT_RESOURCE_NAME"))

    st.markdown(f"- **Runtime**: `{'Vertex AI Agent Engine' if vertex_mode else 'Local Google ADK'}`")
    st.markdown(f"- **SSO Role**: `{ROLE_LABELS.get(st.session_state.get('user_role', 'employee'), 'Employee')}`")
    st.markdown(f"- **Primary LLM**: `{agent.model_name}` {'🟢' if cred_status['ready'] else '🟠'} ({scope_badge})")
    st.markdown(f"- **Fallback LLM**: `{agent.fallback_model_name or 'Disabled'}`")
    st.markdown(
        f"- **Session Cost**: `${st.session_state.get('session_total_cost_usd', 0.0):.5f}` "
        f"(`{st.session_state.get('session_total_tokens', 0):,}` tokens)"
    )
    st.markdown(f"- **RAG Index**: `{len(kb_entries)} policies` (ChromaDB + BM25)")
    st.markdown(f"- **Ticketing**: `{'GitHub + SQLite' if ticketing.is_github_active else 'Local SQLite'}`")
    st.markdown(f"- **GCP Cloud Trace**: {'🟢 Active' if gcp_trace_active else '⚪ Ready (GCP Deploy)'}")
    st.markdown(f"- **LangSmith**: {'🟢 Active' if langsmith_active else '⚪ Standby (optional)'}")
    ac_status = get_access_control_status()
    if ac_status["gate_enabled"]:
        gate_parts = []
        if ac_status["code_required"]:
            gate_parts.append("Code")
        if ac_status["email_whitelist_enabled"]:
            gate_parts.append(f"{ac_status['email_whitelist_count']} Emails")
        st.markdown(f"- **Access Gate**: 🔒 Active (`{' + '.join(gate_parts)}`)")
    if ac_status["max_session_cost_usd"] is not None or ac_status["max_session_queries"] is not None:
        cap_parts = []
        if ac_status["max_session_cost_usd"] is not None:
            cap_parts.append(f"${ac_status['max_session_cost_usd']:.2f}")
        if ac_status["max_session_queries"] is not None:
            cap_parts.append(f"{ac_status['max_session_queries']} queries")
        st.markdown(f"- **Session Cap**: `{' / '.join(cap_parts)}`")
    if ac_status["gate_enabled"]:
        if st.button("🔒 Lock / Sign Out", use_container_width=True):
            st.session_state.access_granted = False
            st.session_state.authenticated_email = ""
            st.rerun()
    st.caption("Configure LLM provider/model & live KB policies in **Tab 3**.")


# =============================================================================
# Main Header & Multi-Tab Navigation
# =============================================================================

st.markdown(
    """
    <div class="brand-header">
        <h1>🛡️ SmartDesk AI — Enterprise IT & HR Operations Agent</h1>
        <p>Grounded Hybrid RAG Policy Resolution · Human-in-the-Loop Support Ticketing · Real-Time Status Tracking</p>
    </div>
    """,
    unsafe_allow_html=True,
)

TAB_CHAT_LABEL = "💬 SmartDesk AI Assistant"
TAB_TICKETS_LABEL = "🎫 Ticket Management Dashboard"
TAB_KB_LABEL = "📚 Knowledge Base & Observability Explorer"

tab_param = (st.query_params.get("tab") or "").strip().lower()
if tab_param == "tickets" or st.query_params.get("id"):
    default_tab = TAB_TICKETS_LABEL
elif tab_param == "kb":
    default_tab = TAB_KB_LABEL
else:
    default_tab = TAB_CHAT_LABEL

tab_chat, tab_tickets, tab_kb = st.tabs(
    [TAB_CHAT_LABEL, TAB_TICKETS_LABEL, TAB_KB_LABEL],
    default=default_tab,
)


# =============================================================================
# TAB 1: SmartDesk AI Conversational Assistant + Interactive HITL Card
# =============================================================================

with tab_chat:
    # Process any queued quick-demo prompt first, then rerun so the sidebar
    # immediately reflects updated Session Cost/Tokens, Trending FAQs, and Employee Email.
    if st.session_state.queued_prompt:
        q = st.session_state.queued_prompt
        st.session_state.queued_prompt = None
        handle_user_message(q)
        st.rerun()

    # Render chat history
    for idx, msg in enumerate(st.session_state.messages):
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])

            if msg["role"] == "assistant":
                # Render verified source citation pills
                # Render transparent restricted-documents notice whenever RBAC filtered out matching docs
                if msg.get("restricted_access_blocked"):
                    blocked_names = ", ".join(msg.get("blocked_doc_titles") or msg.get("blocked_doc_ids") or ["Restricted Policy"])
                    st.info(
                        f"🔒 **Restricted Documents Filtered:** We found some restricted documents having this information "
                        f"(**{blocked_names}**), so the answer might not have full information."
                    )

                sources = msg.get("sources") or []
                if sources:
                    pills_html = "".join(
                        f'<span class="citation-pill">📄 {s["doc_id"]} · {s["title"]}</span>'
                        for s in sources
                    )
                    st.markdown(pills_html, unsafe_allow_html=True)

                # Render ticket created celebration banner
                created = msg.get("created_ticket")
                if created:
                    st.markdown(
                        f"""
                        <div class="ticket-success-card">
                            <strong>✅ Support Ticket Created: {created.get('ticket_id')}</strong><br/>
                            <span style="font-size:0.88rem;">
                                <strong>Category:</strong> {created.get('category')} &nbsp;|&nbsp;
                                <strong>Priority:</strong> {created.get('priority')} &nbsp;|&nbsp;
                                <strong>Backend:</strong> {created.get('backend', 'sqlite').upper()}
                            </span><br/>
                            <span style="font-size:0.84rem; color:#065F46;">
                                SLA: {created.get('sla_guidance', '')}
                            </span>
                        </div>
                        """,
                        unsafe_allow_html=True,
                    )

                # Render collapsible tool/observability trace & FinOps cost transparency
                tool_calls = msg.get("tool_calls") or []
                latency_ms = msg.get("latency_ms")
                confidence = msg.get("confidence")
                total_toks = msg.get("total_tokens", 0)
                est_cost = msg.get("estimated_cost_usd", 0.0)
                model_used = msg.get("model_name")
                used_fb = msg.get("used_fallback_llm", False)
                if tool_calls or latency_ms is not None:
                    meta_parts = []
                    if model_used:
                        fb_tag = " ⚡Failover" if used_fb else ""
                        meta_parts.append(f"Model: {model_used}{fb_tag}")
                    if tool_calls:
                        meta_parts.append("Tools: " + ", ".join(tc["name"] for tc in tool_calls))
                    if confidence is not None:
                        zone = msg.get("confidence_zone")
                        zone_tag = {
                            "high": " 🟢High",
                            "borderline": " 🟡Borderline",
                            "low": " 🔴Low",
                            "restricted_blocked": " 🔒RBAC Restricted",
                        }.get(zone or "", "")
                        meta_parts.append(f"RAG Confidence: {confidence:.1%}{zone_tag}")
                    if msg.get("restricted_access_blocked"):
                        blocked_list = ", ".join(msg.get("blocked_doc_ids") or [])
                        meta_parts.append(f"🛡️ RBAC Withheld: {blocked_list or 'Restricted'}")
                    if total_toks:
                        meta_parts.append(
                            f"Tokens: {total_toks:,} ({msg.get('input_tokens', 0):,} in / {msg.get('output_tokens', 0):,} out)"
                        )
                        meta_parts.append(f"Est. Cost: ${est_cost:.5f}")
                    if latency_ms is not None:
                        meta_parts.append(f"Latency: {latency_ms:.0f} ms")
                    st.markdown(f'<div class="meta-caption">{" · ".join(meta_parts)}</div>', unsafe_allow_html=True)

                    if tool_calls:
                        with st.expander("🔍 Inspect Agent Tool Execution Trace", expanded=False):
                            for tc_i, tc in enumerate(tool_calls, start=1):
                                st.markdown(f"**Step {tc_i}: `{tc['name']}`**")
                                col_a, col_b = st.columns(2)
                                with col_a:
                                    st.caption("Arguments (click top-right icon to copy JSON)")
                                    st.code(
                                        json.dumps(tc.get("args", {}), indent=2, default=str),
                                        language="json",
                                        wrap_lines=True,
                                    )
                                with col_b:
                                    st.caption("Tool Output Summary (click top-right icon to copy JSON)")
                                    resp_preview = dict(tc.get("response") or {})
                                    if "context" in resp_preview and len(str(resp_preview["context"])) > 350:
                                        resp_preview["context"] = str(resp_preview["context"])[:350] + "... [truncated]"
                                    st.code(
                                        json.dumps(resp_preview, indent=2, default=str),
                                        language="json",
                                        wrap_lines=True,
                                        height=300,
                                    )

                # Inline 👍 / 👎 Self-Improvement Feedback Loop (skip initial welcome message)
                if idx > 0:
                    fb_given = msg.get("feedback_given")
                    if fb_given == "up":
                        st.caption("✅ Thanks for your feedback! Marked helpful (👍).")
                    elif fb_given == "down":
                        st.caption("📝 Feedback logged (👎) for Admin review & prompt/KB improvement.")
                    else:
                        fb_c1, fb_c2, _ = st.columns([0.9, 1.3, 5.5])
                        with fb_c1:
                            if st.button("👍 Helpful", key=f"fb_up_{idx}", use_container_width=True):
                                feedback_store.submit_feedback(
                                    session_id=st.session_state.session_id,
                                    rating="up",
                                    user_query=msg.get("user_query", ""),
                                    assistant_response=msg.get("content", ""),
                                    model_name=msg.get("model_name", agent.model_name),
                                    employee_email=st.session_state.sidebar_email,
                                    rag_confidence=msg.get("confidence"),
                                    cited_sources=[s["doc_id"] for s in sources],
                                    tools_called=[tc["name"] for tc in tool_calls],
                                )
                                msg["feedback_given"] = "up"
                                msg["show_down_form"] = False
                                st.rerun()
                        with fb_c2:
                            if st.button("👎 Needs Work", key=f"fb_down_{idx}", use_container_width=True):
                                msg["show_down_form"] = not msg.get("show_down_form", False)
                                st.rerun()

                        if msg.get("show_down_form"):
                            with st.form(key=f"fb_down_form_{idx}"):
                                fb_cat = st.selectbox(
                                    "What went wrong?",
                                    FEEDBACK_ISSUE_CATEGORIES,
                                    key=f"fb_cat_{idx}",
                                )
                                fb_note = st.text_input(
                                    "Additional details (optional — helps admins debug prompt or policy)",
                                    placeholder="e.g., Quoted outdated PTO cap or missed VPN split-tunnel rule",
                                    key=f"fb_note_{idx}",
                                )
                                sub_col1, sub_col2 = st.columns([1.4, 1.0])
                                with sub_col1:
                                    submitted_fb = st.form_submit_button("📩 Submit Feedback", type="primary")
                                with sub_col2:
                                    cancelled_fb = st.form_submit_button("Cancel")
                                if submitted_fb:
                                    feedback_store.submit_feedback(
                                        session_id=st.session_state.session_id,
                                        rating="down",
                                        user_query=msg.get("user_query", ""),
                                        assistant_response=msg.get("content", ""),
                                        model_name=msg.get("model_name", agent.model_name),
                                        employee_email=st.session_state.sidebar_email,
                                        issue_category=fb_cat,
                                        comment=fb_note,
                                        rag_confidence=msg.get("confidence"),
                                        cited_sources=[s["doc_id"] for s in sources],
                                        tools_called=[tc["name"] for tc in tool_calls],
                                    )
                                    msg["feedback_given"] = "down"
                                    msg["show_down_form"] = False
                                    st.rerun()
                                if cancelled_fb:
                                    msg["show_down_form"] = False
                                    st.rerun()

    # Interactive Inline-Editable Human-in-the-Loop (HITL) Confirmation Card
    live_state = agent.get_session_state(session_id=st.session_state.session_id)
    pending_draft = live_state.get("pending_ticket_draft")
    if pending_draft:
        st.markdown(
            f"""
            <div class="hitl-card">
                <h4>⚠️ Human-in-the-Loop Confirmation Required</h4>
                <p style="margin:0; font-size:0.9rem;">
                    Review or edit any field below before SmartDesk AI submits this ticket.
                    <strong>Expected SLA:</strong> {pending_draft.get('sla_guidance', '')}
                </p>
            </div>
            """,
            unsafe_allow_html=True,
        )
        cat_choices = [
            "IT Support",
            "HR Policies",
            "Workplace & Facilities",
            "Physical Security",
            "General Operations",
        ]
        prio_choices = ["Low", "Medium", "High", "Critical"]
        curr_cat = pending_draft.get("category", "IT Support")
        curr_prio = pending_draft.get("priority", "Medium")

        with st.form(key="hitl_editable_confirm_form"):
            h_col1, h_col2 = st.columns([2.2, 1.4])
            with h_col1:
                edit_t_title = st.text_input("Ticket Title", value=pending_draft.get("title", ""))
            with h_col2:
                edit_t_email = st.text_input("Employee Email", value=pending_draft.get("employee_email", ""))

            h_col3, h_col4 = st.columns(2)
            with h_col3:
                edit_t_cat = st.selectbox(
                    "Category",
                    cat_choices,
                    index=cat_choices.index(curr_cat) if curr_cat in cat_choices else 0,
                )
            with h_col4:
                edit_t_prio = st.selectbox(
                    "Priority",
                    prio_choices,
                    index=prio_choices.index(curr_prio) if curr_prio in prio_choices else 1,
                )

            edit_t_desc = st.text_area(
                "Description (includes auto-attached KB search handoff context)",
                value=pending_draft.get("description", ""),
                height=115,
            )

            btn_col1, btn_col2, _ = st.columns([1.6, 1.2, 3.2])
            with btn_col1:
                confirm_clicked = st.form_submit_button("✅ Confirm & Submit Ticket", type="primary", use_container_width=True)
            with btn_col2:
                cancel_clicked = st.form_submit_button("❌ Cancel Draft", use_container_width=True)

            if confirm_clicked:
                st.session_state.messages.append(
                    {"role": "user", "content": "✅ Confirmed — please submit this support ticket."}
                )
                with st.spinner("Submitting confirmed ticket..."):
                    resp = agent.confirm_pending_ticket(
                        session_id=st.session_state.session_id,
                        title=edit_t_title,
                        description=edit_t_desc,
                        category=edit_t_cat,
                        priority=edit_t_prio,
                        employee_email=edit_t_email,
                    )
                append_agent_response(resp)
                st.rerun()
            if cancel_clicked:
                st.session_state.messages.append(
                    {"role": "user", "content": "❌ Cancel this ticket draft."}
                )
                with st.spinner("Cancelling draft..."):
                    resp = agent.cancel_pending_ticket(session_id=st.session_state.session_id)
                append_agent_response(resp)
                st.rerun()

    # Main chat input
    user_input = st.chat_input("Ask an IT, HR, Onboarding, or Payroll question — or check your ticket status...")
    if user_input:
        handle_user_message(user_input)
        st.rerun()


# =============================================================================
# TAB 2: Live Ticket Management Dashboard
# =============================================================================

with tab_tickets:
    header_col, refresh_col = st.columns([5, 1])
    with header_col:
        st.subheader("🎫 Enterprise Support Ticket Tracker")
        st.caption(f"Active Backend: **{ticketing.get_backend_status()}**")
    with refresh_col:
        if st.button("🔄 Refresh", key="refresh_tickets", use_container_width=True):
            st.rerun()

    active_role_t2 = normalize_user_role(st.session_state.get("user_role", "employee"))
    active_email_t2 = (
        st.session_state.get("sidebar_email")
        or current_state.get("employee_email")
        or ""
    ).strip().lower()
    is_privileged_ops_t2 = active_role_t2 in ("hr_staff", "it_admin")

    raw_tickets = ticketing.list_all_tickets(limit=100)
    if is_privileged_ops_t2:
        all_tickets = raw_tickets
        st.success(
            f"🛡️ **Privileged Ops Queue ({ROLE_LABELS.get(active_role_t2, active_role_t2)}):** "
            f"Full cross-employee visibility enabled ({len(all_tickets)} tickets)."
        )
    elif active_email_t2:
        all_tickets = [
            t for t in raw_tickets
            if (t.employee_email or "").strip().lower() == active_email_t2
        ]
        st.info(
            f"🔒 **Employee Privacy Scope:** Showing only tickets belonging to **`{active_email_t2}`** "
            f"({len(all_tickets)} found). Colleague tickets are hidden for standard employees — "
            "switch **SSO Role Profile** to **HR Staff** or **IT Admin** in the sidebar for full ops queue visibility."
        )
    else:
        all_tickets = []
        st.info(
            "🔒 **Employee Privacy Scope:** Enter your **Corporate Email** in the sidebar "
            "(or share it in Tab 1 chat) to view your own support tickets. Colleague tickets are hidden for standard employees."
        )

    # Top KPI strip
    total_cnt = len(all_tickets)
    open_cnt = sum(1 for t in all_tickets if t.status == TicketStatus.OPEN.value)
    in_prog_cnt = sum(1 for t in all_tickets if t.status == TicketStatus.IN_PROGRESS.value)
    urgent_cnt = sum(
        1
        for t in all_tickets
        if t.priority in (TicketPriority.HIGH.value, TicketPriority.CRITICAL.value)
    )

    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Total Tickets", total_cnt)
    k2.metric("Open", open_cnt)
    k3.metric("In Progress", in_prog_cnt)
    k4.metric("High / Critical", urgent_cnt)

    st.divider()

    # Filter bar
    query_ticket_id = (st.query_params.get("id") or "").strip()
    if query_ticket_id:
        banner_l, banner_r = st.columns([4.5, 1.5])
        with banner_l:
            st.info(f"🔎 Deep-linked directly to ticket **`{query_ticket_id}`**.")
        with banner_r:
            if st.button("✖ Show All Tickets", key="clear_ticket_deeplink", use_container_width=True):
                st.query_params.clear()
                st.rerun()

    f_col1, f_col2, f_col3 = st.columns([2.5, 1.2, 1.2])
    with f_col1:
        search_filter = st.text_input(
            "Filter by Ticket ID, Email, or Title",
            value=query_ticket_id,
            placeholder="e.g., IT-2847 or jane.doe@novatech.com",
        )
    with f_col2:
        status_filter = st.selectbox(
            "Status",
            ["All", "Open", "In Progress", "Resolved", "Closed"],
        )
    with f_col3:
        priority_filter = st.selectbox(
            "Priority",
            ["All", "Critical", "High", "Medium", "Low"],
        )

    filtered = []
    q_low = search_filter.strip().lower()
    for t in all_tickets:
        if status_filter != "All" and t.status != status_filter:
            continue
        if priority_filter != "All" and t.priority != priority_filter:
            continue
        if q_low and not (
            q_low in t.ticket_id.lower()
            or q_low in t.employee_email.lower()
            or q_low in t.title.lower()
        ):
            continue
        filtered.append(t)

    if not filtered:
        if query_ticket_id and not is_privileged_ops_t2:
            st.warning(
                f"🔒 **Access Restricted:** Ticket **`{query_ticket_id}`** is not visible under your current "
                "Employee role/email. You can only view your own support tickets unless signed in as HR Staff or IT Admin."
            )
        else:
            st.info("No tickets match the current filters.")
    else:
        for t in filtered:
            expanded_default = bool(query_ticket_id and query_ticket_id.upper() == t.ticket_id.upper())
            with st.expander(
                f"**{t.ticket_id}** — {t.title}  |  `{t.employee_email}`  |  {t.status} ({t.priority})",
                expanded=expanded_default,
            ):
                meta_l, meta_r = st.columns([3, 1.5])
                with meta_l:
                    st.markdown(
                        f"{render_status_pill(t.status)} &nbsp; {render_priority_pill(t.priority)} &nbsp; "
                        f"<span class='citation-pill'>{t.category}</span> &nbsp; "
                        f"<span class='meta-caption'>Backend: <code>{t.backend}</code></span>",
                        unsafe_allow_html=True,
                    )
                    st.markdown(f"**Employee:** `{t.employee_email}`")
                    st.markdown("**Description:**")
                    st.write(t.description)
                with meta_r:
                    st.caption(f"Created: {t.created_at[:19].replace('T', ' ')} UTC")
                    st.caption(f"Updated: {t.updated_at[:19].replace('T', ' ')} UTC")
                    if t.url.startswith(("http://", "https://", "/")):
                        st.markdown(f"[Open Ticket Link]({t.url})")

                st.markdown("---")
                st.markdown(f"**Technician & Activity Comments ({len(t.comments)})**")
                if not t.comments:
                    st.caption("No comments yet.")
                else:
                    for c in t.comments:
                        quoted_body = c.comment.replace("\n", "  \n> ")
                        st.markdown(
                            f"> **{c.author}** · _{c.created_at[:19].replace('T', ' ')} UTC_  \n> {quoted_body}"
                        )

                # Inline Add Comment form
                default_author = (
                    ("HR People Ops" if active_role_t2 == "hr_staff" else "IT Service Desk")
                    if is_privileged_ops_t2
                    else (active_email_t2 or "Employee")
                )
                with st.form(key=f"comment_form_{t.ticket_id}", clear_on_submit=True):
                    c_col1, c_col2 = st.columns([1.3, 3.2])
                    with c_col1:
                        author_name = st.text_input("Author", value=default_author, key=f"author_{t.ticket_id}")
                    with c_col2:
                        note_text = st.text_input(
                            "Add update / comment",
                            placeholder="Enter technician update or follow-up note...",
                            key=f"note_{t.ticket_id}",
                        )
                    submitted = st.form_submit_button("💬 Post Comment")
                    if submitted and note_text.strip():
                        ok = ticketing.add_comment(
                            ticket_id=t.ticket_id,
                            author=author_name.strip() or "Support Staff",
                            comment=note_text.strip(),
                        )
                        if ok:
                            st.success(f"Comment added to {t.ticket_id}.")
                            st.rerun()
                        else:
                            st.error("Failed to post comment.")


# =============================================================================
# TAB 3: Knowledge Base & Observability Explorer
# =============================================================================

with tab_kb:
    st.subheader("📚 Hybrid RAG Knowledge Base & Observability Explorer")

    # Retrieval Benchmark KPIs from Step 2 Report
    if eval_report and "metrics" in eval_report:
        m = eval_report["metrics"]
        st.markdown("#### 📊 Verified Retrieval Benchmark (118 Ground-Truth Queries)")
        b1, b2, b3, b4, b5 = st.columns(5)
        b1.metric("Hit Rate @ 1", f"{m.get('hit_rate_at_1_pct', 0):.1f}%")
        b2.metric("Hit Rate @ 3", f"{m.get('hit_rate_at_3_pct', 0):.1f}%")
        b3.metric("MRR", f"{m.get('mrr', 0):.3f}")
        b4.metric("Gap Escalation Recall", f"{m.get('escalation_recall_pct', 0):.1f}%")
        b5.metric("Avg Retrieval Latency", f"{m.get('avg_latency_ms', 0):.0f} ms")
        st.caption(
            f"Dense: `{eval_report.get('model_dense')}` · "
            f"Sparse: `{eval_report.get('model_sparse')}` · "
            f"Fusion: `{eval_report.get('fusion_algorithm')}`"
        )
        st.divider()

    # Step 6 Generation Evaluation Scorecard (LLM-as-a-Judge)
    if gen_eval_report and "summary" in gen_eval_report:
        gs = gen_eval_report["summary"]
        st.markdown("#### 🧪 Verified Generation Quality Scorecard (LLM-as-a-Judge · 16 End-to-End Queries)")
        g1, g2, g3, g4, g5 = st.columns(5)
        g1.metric("Faithfulness", f"{gs.get('avg_faithfulness', 0):.1%}")
        g2.metric("Answer Relevancy", f"{gs.get('avg_answer_relevancy', 0):.1%}")
        g3.metric("Citation Accuracy", f"{gs.get('citation_accuracy_pct', 0):.1f}%")
        g4.metric("Zero-Hallucination", f"{gs.get('zero_hallucination_rate_pct', 0):.1f}%")
        g5.metric("HITL Restraint", f"{gs.get('hitl_restraint_pct', 0):.1f}%")
        st.caption(
            f"Agent: `{gen_eval_report.get('agent_model')}` · "
            f"Judge: `{gen_eval_report.get('judge_model')}` · "
            f"Avg E2E Latency: `{gs.get('avg_e2e_latency_ms', 0):.0f} ms`"
        )
        st.divider()

    # Live Hybrid Search Inspector (Role-Aware Pre-Retrieval RBAC + 3-Zone Gate)
    st.markdown("#### 🔎 Live Hybrid Search & 3-Zone Confidence Gate Sandbox")
    s_col1, s_col2, s_col3 = st.columns([3.2, 1.3, 1.1])
    with s_col1:
        sandbox_query = st.text_input(
            "Test any employee query against ChromaDB + BM25 + RRF:",
            placeholder="e.g., What are the 2026 salary bands for a Senior Software Engineer?",
        )
    with s_col2:
        sandbox_role = st.selectbox(
            "Simulate SSO Role",
            list(VALID_ROLES),
            index=list(VALID_ROLES).index(st.session_state.get("user_role", "employee")),
            format_func=lambda r: ROLE_LABELS.get(r, r),
            key="sandbox_role_select",
        )
    with s_col3:
        st.write("")
        st.write("")
        run_sandbox = st.button("🚀 Run Hybrid Search", use_container_width=True)

    if run_sandbox and sandbox_query.strip():
        res = retriever.retrieve(query=sandbox_query.strip(), top_n=3, user_role=sandbox_role)
        gate_label = {
            "high": "🟢 High — Answer from KB",
            "borderline": "🟡 Borderline — Answer + Offer Ticket",
            "low": "🔴 Low — Escalate to Ticket",
            "restricted_blocked": "🔒 RBAC Restricted — Escalate",
        }.get(res.confidence_zone, "🚨 Escalate to Ticket" if res.escalation_needed else "✅ Answer from KB")

        c_col1, c_col2, c_col3 = st.columns(3)
        c_col1.metric("Normalized Confidence", f"{res.confidence:.1%}")
        c_col2.metric("Gate Decision", gate_label)
        c_col3.metric("Suggested Domain", res.suggested_category)
        st.progress(min(max(res.confidence, 0.0), 1.0))

        if res.restricted_access_blocked:
            blocked_names = ", ".join(res.blocked_doc_titles or res.blocked_doc_ids)
            st.warning(
                f"🛡️ **Pre-Retrieval RBAC Filter:** We found some restricted documents having this information "
                f"(**{blocked_names}**), which were filtered out BEFORE vector & BM25 scoring for role "
                f"**`{ROLE_LABELS.get(sandbox_role, sandbox_role)}`**, so the answer might not have full information. "
                "Authorized documents below are still scored normally by the 3-Zone Confidence Gate. "
                "Switch role to `HR Staff` or `IT Admin` above to compare!"
            )

        # Post-Retrieval Confidence & Gate Decision Breakdown (explains exact scoring & why chunks are kept vs dropped)
        with st.container(border=True):
            st.markdown("##### 🧮 Post-Retrieval Confidence & Gate Decision Breakdown")
            low_thr = res.metadata.get("threshold", 0.38)
            high_thr = res.metadata.get("high_threshold", 0.58)
            hybrid_mode = retriever.has_real_embeddings

            if not res.chunks:
                st.markdown(
                    "- **Outcome:** `0` authorized chunks matched → Confidence **`0.0%`** → **Escalates to Support Ticket**."
                )
            else:
                top_c = res.chunks[0]
                rrf_norm = min(1.0, top_c.score / top_c.rrf_max) if top_c.rrf_max else 0.0
                dense_val = top_c.dense_score if top_c.dense_score is not None else 0.0
                bm25_val = top_c.sparse_score if top_c.sparse_score is not None else 0.0
                bm25_norm = min(1.0, bm25_val / 15.0)

                if res.escalation_needed and abs(res.confidence - 0.15) < 1e-6:
                    st.markdown(
                        f"- **1. Known Knowledge-Gap Rule Triggered:** Query matched a deliberate out-of-scope gap pattern → "
                        f"confidence forced to **`15.0%`** (`< {low_thr:.0%}` Low threshold).\n"
                        f"- **2. Action Taken After Retrieval:** All **{len(res.chunks)}** retrieved candidates below are "
                        f"**DROPPED (`sources: []`)** before calling the LLM so it never cites unrelated policies — "
                        f"agent prompts for a **{res.suggested_category}** support ticket instead."
                    )
                elif res.escalation_needed:
                    if hybrid_mode:
                        dense_status = f"`{dense_val:.3f}` < `0.42` ❌ Low Semantic Match" if dense_val < 0.42 else f"`{dense_val:.3f}` ≥ `0.42` ✅"
                        bm25_status = f"`{bm25_val:.2f}` < `15.0` ❌ Not a Strong Keyword Match" if bm25_val < 15.0 else f"`{bm25_val:.2f}` ≥ `15.0` ✅"
                        st.markdown(
                            f"- **1. Top #1 Authorized Candidate Evaluated (`{top_c.doc_id}`):** "
                            f"Dense Cosine = {dense_status} · BM25 = {bm25_status} · RRF = `{rrf_norm:.1%}`\n"
                            f"- **2. Weak-Signal Guard Triggered (`Dense < 0.42` AND `BM25 < 15.0`):** "
                            f"Relative RRF rank is ignored so weak matches cannot inflate confidence. "
                            f"Confidence capped via `min(0.35, 0.50 × Dense + 0.25 × BM25_norm)` = **`{res.confidence:.1%}`** "
                            f"(`< {low_thr:.0%}` Low threshold).\n"
                            f"- **3. Action Taken After Retrieval:** All **{len(res.chunks)}** candidates below are "
                            f"**DROPPED (`sources: []`)** before calling the LLM (prevents citing unrelated policies & saves tokens) → "
                            f"agent escalates to a **{res.suggested_category}** support ticket."
                        )
                    else:
                        st.markdown(
                            f"- **1. Top #1 Authorized Candidate (`{top_c.doc_id}`, Offline BM25-Only Mode):** "
                            f"BM25 = `{bm25_val:.2f}` (`< 5.5` weak-signal cutoff) · RRF = `{rrf_norm:.1%}`\n"
                            f"- **2. Confidence Capped:** `min(0.35, RRF_norm × BM25_norm)` = **`{res.confidence:.1%}`** (`< {low_thr:.0%}`).\n"
                            f"- **3. Action Taken After Retrieval:** All **{len(res.chunks)}** candidates below are **DROPPED (`sources: []`)** → escalates to ticket."
                        )
                else:
                    if hybrid_mode:
                        formula_line = (
                            f"`0.40 × RRF_norm ({rrf_norm:.3f}) + 0.40 × Dense ({dense_val:.3f}) + "
                            f"0.20 × BM25_norm ({bm25_norm:.3f})` → Final Confidence **`{res.confidence:.1%}`**"
                        )
                        guard_note = (
                            f"Passed weak-signal guard (`Dense ≥ 0.42` or `BM25 ≥ 15.0` — "
                            f"actual Dense: `{dense_val:.3f}`, BM25: `{bm25_val:.2f}`)."
                        )
                    else:
                        formula_line = (
                            f"`0.55 × RRF_norm ({rrf_norm:.3f}) + 0.45 × BM25_norm ({bm25_norm:.3f})` "
                            f"→ Final Confidence **`{res.confidence:.1%}`** *(Offline BM25-only mode)*"
                        )
                        guard_note = f"Passed offline BM25 guard (`BM25 {bm25_val:.2f} ≥ 5.5`)."

                    if res.confidence_zone == "borderline":
                        action_line = (
                            f"**Borderline Zone (`{low_thr:.0%} – {high_thr:.0%}`):** All **{len(res.chunks)}** candidates below "
                            "are **KEPT & sent to the LLM** as full parent policies → answers with citations **+ proactive ticket offer**."
                        )
                    else:
                        action_line = (
                            f"**High Zone (`≥ {high_thr:.0%}`):** All **{len(res.chunks)}** candidates below "
                            "are **KEPT & sent to the LLM** as full parent policies → **direct cited answer**."
                        )

                    st.markdown(
                        f"- **1. Top #1 Authorized Candidate (`{top_c.doc_id}`):** {guard_note}\n"
                        f"- **2. 3-Signal Confidence Formula:** {formula_line}\n"
                        f"- **3. Action Taken After Retrieval:** {action_line}"
                    )

            st.caption(
                f"3-Zone Thresholds: 🔴 Low / Drop & Escalate (< {low_thr:.0%})  ·  "
                f"🟡 Borderline / Answer + Offer Ticket ({low_thr:.0%}–{high_thr:.0%})  ·  "
                f"🟢 High / Direct Cited Answer (≥ {high_thr:.0%})"
            )

        if res.chunks:
            if res.escalation_needed:
                st.markdown("**🗑️ Top 3 Candidates Retrieved (Dropped Before LLM — Shown Here for Debugging):**")
            else:
                st.markdown("**✅ Top 3 Ranked Chunks (Sent to LLM as Full Parent Policies):**")
            for rank_i, ch in enumerate(res.chunks, start=1):
                dense_lbl = f"{ch.dense_score:.3f} (#{ch.dense_rank})" if ch.dense_score is not None else "N/A"
                sparse_lbl = f"{ch.sparse_score:.2f} (#{ch.sparse_rank})" if ch.sparse_score is not None else "N/A"
                with st.expander(
                    f"#{rank_i} · **{ch.doc_id}** — {ch.title}  |  "
                    f"RRF: `{ch.score:.4f}/{ch.rrf_max:.4f}` (`{ch.rrf_normalized_pct:.1f}%`)  |  "
                    f"Dense: `{dense_lbl}`  |  BM25: `{sparse_lbl}`",
                    expanded=(rank_i == 1),
                ):
                    st.caption(f"Domain: {ch.domain} · Category: {ch.category} · Chunk ID: {ch.chunk_id}")
                    st.write(ch.text)

    st.divider()

    # Admin: Dynamic Trending FAQs Analytics (Rolling 30-Day Window)
    faq_stats = faq_analytics.get_summary_stats(days=30)
    faq_badge = (
        f"({faq_stats['total_hits']} hits · {faq_stats['unique_policies']} policies)"
        if faq_stats["total_hits"] > 0
        else "(Ready — ask policy questions in Tab 1)"
    )
    with st.expander(f"🔥 Admin: Trending FAQs Analytics — Last 30 Days {faq_badge}", expanded=False):
        st.caption(
            "Automatically clusters differently phrased questions by their #1 matched Knowledge Base policy (`doc_id`), "
            "counted once per session over a rolling 30-day window. Displays PII-safe canonical questions only."
        )
        fq1, fq2, fq3 = st.columns(3)
        fq1.metric("30-Day FAQ Hits", faq_stats["total_hits"])
        fq2.metric("Unique Policies Asked", faq_stats["unique_policies"])
        fq3.metric("Unique Sessions", faq_stats["unique_sessions"])

        top_faqs_table = faq_analytics.get_trending_faqs(days=30, limit=15)
        if not top_faqs_table:
            st.info("No policy hits recorded in the last 30 days yet. Ask any policy question in Tab 1 to populate Trending FAQs.")
        else:
            st.dataframe(
                [
                    {
                        "Policy ID": row["doc_id"],
                        "Domain": row["domain"],
                        "Policy Title": row["title"],
                        "Canonical Question (Shown in Sidebar)": row["canonical_question"],
                        "30d Hits": row["hit_count"],
                        "Last Asked (UTC)": row["last_asked"][:19].replace("T", " "),
                    }
                    for row in top_faqs_table
                ],
                use_container_width=True,
                hide_index=True,
            )
            st.download_button(
                "📥 Download Trending FAQs Report (CSV)",
                data=faq_analytics.export_csv(days=30),
                file_name="smartdesk_trending_faqs_30d.csv",
                mime="text/csv",
                key="dl_trending_faqs_csv",
            )

    st.divider()

    # Admin: Closed-Loop User Feedback Analytics, Triage & Eval Export
    fb_summary = feedback_store.get_summary_metrics()
    fb_header_badge = (
        f"({fb_summary['total']} logged · {fb_summary['open_investigations']} open 👎)"
        if fb_summary["total"] > 0
        else "(Ready — collect 👍 / 👎 in Tab 1)"
    )
    with st.expander(f"📊 Admin: User Feedback Loop & Debugging Report {fb_header_badge}", expanded=False):
        st.caption(
            "Tracks employee 👍 / 👎 feedback alongside exact query, AI answer, active model, RAG confidence, "
            "and tool traces so admins can triage prompt/policy issues and export thumbs-down cases into regression evals."
        )

        fm1, fm2, fm3, fm4 = st.columns(4)
        fm1.metric("Total Feedback", fb_summary["total"])
        fm2.metric("CSAT Score (👍 %)", f"{fb_summary['csat_pct']:.1f}%" if fb_summary["total"] else "—")
        fm3.metric("Thumbs Down (👎)", fb_summary["thumbs_down"])
        fm4.metric("Open Investigations", fb_summary["open_investigations"])

        if fb_summary["down_by_category"]:
            st.markdown(
                "**Top Thumbs-Down Issue Categories:** "
                + " · ".join(f"`{cat}` ({cnt})" for cat, cnt in fb_summary["down_by_category"].items())
            )

        # Export buttons for reporting & regression eval flywheel
        exp_c1, exp_c2 = st.columns(2)
        with exp_c1:
            st.download_button(
                "📥 Download Full Feedback Report (CSV)",
                data=feedback_store.export_csv(),
                file_name="smartdesk_feedback_report.csv",
                mime="text/csv",
                use_container_width=True,
                key="dl_feedback_csv",
            )
        with exp_c2:
            st.download_button(
                "🧪 Export 👎 Cases as Regression Evals (JSON)",
                data=feedback_store.export_regression_eval_json(),
                file_name="smartdesk_regression_eval_candidates.json",
                mime="application/json",
                use_container_width=True,
                key="dl_feedback_eval_json",
            )

        st.markdown("---")
        ff1, ff2 = st.columns(2)
        with ff1:
            fb_rating_choice = st.selectbox(
                "Filter by Rating",
                ["All", "👎 Down Only", "👍 Up Only"],
                key="admin_fb_rating_filter",
            )
        with ff2:
            fb_status_choice = st.selectbox(
                "Filter by Triage Status",
                ["All"] + FEEDBACK_STATUSES,
                key="admin_fb_status_filter",
            )

        rating_arg = "down" if "Down" in fb_rating_choice else ("up" if "Up" in fb_rating_choice else "All")
        fb_rows = feedback_store.list_feedback(rating_filter=rating_arg, status_filter=fb_status_choice, limit=50)

        if not fb_rows:
            st.info("No feedback records match the current filters. Submit 👍 or 👎 on any Tab 1 answer to populate this report.")
        else:
            for rec in fb_rows:
                icon = "👍" if rec["rating"] == "up" else "👎"
                conf_txt = f"{rec['rag_confidence']:.1%}" if rec["rag_confidence"] is not None else "N/A"
                st.markdown(
                    f"**#{rec['id']} {icon} [{rec['status']}] · {rec['issue_category']}**  "
                    f"— Model: `{rec['model_name']}` · RAG Conf: `{conf_txt}` · "
                    f"_{rec['created_at'][:19].replace('T', ' ')} UTC_"
                )
                st.markdown(f"- **User Query (`{rec['employee_email']}`):** {rec['user_query'] or '*(N/A)*'}")
                if rec["comment"]:
                    st.markdown(f"- **User Feedback Note:** _{rec['comment']}_")
                st.markdown(
                    f"- **Tools:** `{', '.join(rec['tools_called']) or 'None'}` · "
                    f"**Cited Sources:** `{', '.join(rec['cited_sources']) or 'None'}`"
                )
                st.caption(f"AI Response Preview: {rec['assistant_response'][:260]}{'...' if len(rec['assistant_response']) > 260 else ''}")

                if rec["rating"] == "down":
                    t_c1, t_c2, _ = st.columns([1.2, 1.2, 4.0])
                    with t_c1:
                        if rec["status"] != "Reviewed" and st.button("🔎 Mark Reviewed", key=f"fb_rev_{rec['id']}", use_container_width=True):
                            feedback_store.update_status(rec["id"], "Reviewed")
                            st.rerun()
                    with t_c2:
                        if rec["status"] != "Resolved" and st.button("✅ Mark Resolved", key=f"fb_res_{rec['id']}", use_container_width=True):
                            feedback_store.update_status(rec["id"], "Resolved")
                            st.rerun()
                st.markdown("---")

    st.divider()

    # Admin: Runtime LLM Provider & Model Configuration (LiteLLM Provider-Agnostic)
    with st.expander("🤖 Admin: LLM Provider & Model Configuration (Hot-Swap via LiteLLM)", expanded=False):
        st.caption(
            "Switch LLM provider or model at runtime without restarting the app or losing active chat sessions. "
            "API keys entered here stay strictly in memory for the current session and are never written to disk."
        )
        curr_provider, curr_short_model = parse_provider_and_model(agent.model_name)
        providers_list = list_providers()
        default_prov_idx = providers_list.index(curr_provider) if curr_provider in providers_list else 0

        cfg_col1, cfg_col2 = st.columns([1.4, 2.2])
        with cfg_col1:
            selected_provider = st.selectbox(
                "LLM Provider",
                providers_list,
                index=default_prov_idx,
                key="admin_llm_provider_select",
            )
            prov_spec = PROVIDER_CATALOG[selected_provider]
            st.caption(prov_spec["notes"])
        with cfg_col2:
            preset_models = prov_spec.get("models") or []
            if preset_models:
                model_options = preset_models + ["Custom model ID..."]
                default_m_idx = (
                    preset_models.index(curr_short_model)
                    if (selected_provider == curr_provider and curr_short_model in preset_models)
                    else 0
                )
                chosen_preset = st.selectbox(
                    "Model",
                    model_options,
                    index=default_m_idx,
                    key="admin_llm_model_select",
                )
                if chosen_preset == "Custom model ID...":
                    selected_model_id = st.text_input(
                        "Custom Model ID",
                        value=curr_short_model if selected_provider == curr_provider else prov_spec["default_model"],
                        placeholder="e.g., gpt-4.1-mini or gemini-2.5-pro",
                        key="admin_llm_custom_model",
                    )
                else:
                    selected_model_id = chosen_preset
            else:
                selected_model_id = st.text_input(
                    "LiteLLM Model Identifier (<provider>/<model>)",
                    value=agent.model_name if selected_provider == curr_provider else prov_spec["default_model"],
                    placeholder="e.g., groq/llama-3.3-70b-versatile or azure/gpt-4o",
                    key="admin_llm_raw_model",
                )

        key_col1, key_col2 = st.columns([2, 1.6])
        with key_col1:
            env_hint = prov_spec.get("env_var") or "Provider API Key"
            session_key_input = st.text_input(
                f"Session API Key Override ({env_hint}) — optional",
                value=st.session_state.get("llm_session_api_key", ""),
                type="password",
                placeholder="Leave blank to use environment variable",
                key="admin_llm_key_input",
            )
        with key_col2:
            api_base_input = st.text_input(
                "Custom API Base URL (optional)",
                value=st.session_state.get("llm_api_base", ""),
                placeholder="e.g., http://localhost:11434 for Ollama",
                key="admin_llm_base_input",
            )

        preview_route = resolve_model_string(selected_provider, selected_model_id)
        preview_creds = get_provider_credential_status(selected_provider, session_api_key=session_key_input)
        cred_badge = (
            f"🟢 Credentials ready (`{preview_creds['source']}`)"
            if preview_creds["ready"]
            else f"🟠 Missing `{preview_creds['env_var']}` (set in `.env` or enter key above)"
        )
        st.markdown(f"**Target Primary Route:** `{preview_route}` &nbsp;·&nbsp; {cred_badge}")

        # Secondary Fallback LLM Configuration (Principle #5: LLM Resilience)
        st.markdown("**🔄 Secondary Fallback LLM (Auto-Failover if Primary Fails)**")
        fb_col1, fb_col2 = st.columns([1.8, 1.8])
        curr_fb = agent.fallback_model_name or "None (Disabled)"
        fb_choices = list(FALLBACK_MODEL_PRESETS)
        if curr_fb not in fb_choices:
            fb_choices.append(curr_fb)
        fb_choices.append("Custom fallback model...")
        with fb_col1:
            chosen_fb = st.selectbox(
                "Fallback Model",
                fb_choices,
                index=fb_choices.index(curr_fb) if curr_fb in fb_choices else 0,
                key="admin_llm_fallback_select",
            )
            if chosen_fb == "Custom fallback model...":
                fallback_route = st.text_input(
                    "Custom Fallback LiteLLM Route",
                    value=agent.fallback_model_name or "",
                    placeholder="e.g., gemini/gemini-2.5-flash",
                    key="admin_llm_fallback_custom",
                ).strip()
            elif chosen_fb == "None (Disabled)":
                fallback_route = ""
            else:
                fallback_route = chosen_fb
        with fb_col2:
            fallback_key_input = st.text_input(
                "Fallback API Key Override (optional)",
                value=st.session_state.get("llm_fallback_api_key", ""),
                type="password",
                placeholder="Leave blank to use provider env var",
                key="admin_llm_fallback_key",
            )

        apply_scope = st.radio(
            "Apply Scope",
            ["🌐 All Users (Application-Wide)", "👤 My Session Only"],
            index=0 if st.session_state.get("llm_scope") == "global" else 1,
            horizontal=True,
            key="admin_llm_scope_radio",
            help="Application-Wide updates all active & new browser sessions on this server; My Session Only affects only your tab.",
        )

        act_col1, act_col2 = st.columns([1.8, 1.8])
        with act_col1:
            if st.button("✅ Apply Model Configuration", type="primary", key="apply_llm_config", use_container_width=True):
                if not selected_model_id.strip():
                    st.error("Please enter a valid model identifier.")
                else:
                    clean_key = session_key_input.strip()
                    clean_base = api_base_input.strip()
                    clean_fb_key = fallback_key_input.strip()
                    if apply_scope.startswith("🌐"):
                        gcfg = get_global_llm_config()
                        gcfg["provider"] = selected_provider
                        gcfg["model_name"] = preview_route
                        gcfg["api_key"] = clean_key
                        gcfg["api_base"] = clean_base
                        gcfg["fallback_model_name"] = fallback_route
                        gcfg["fallback_api_key"] = clean_fb_key
                        gcfg["version"] += 1
                        st.session_state.llm_scope = "global"
                        st.session_state.synced_global_llm_version = gcfg["version"]
                    else:
                        st.session_state.llm_scope = "session"
                        st.session_state.llm_session_api_key = clean_key
                        st.session_state.llm_api_base = clean_base
                        st.session_state.llm_fallback_model = fallback_route
                        st.session_state.llm_fallback_api_key = clean_fb_key

                    st.session_state.llm_provider = selected_provider
                    applied = agent.switch_model(
                        model_name=preview_route,
                        api_key=clean_key or None,
                        api_base=clean_base or None,
                        fallback_model_name=fallback_route or None,
                        fallback_api_key=clean_fb_key or None,
                    )
                    scope_txt = "all users (Application-Wide)" if apply_scope.startswith("🌐") else "your session only"
                    st.success(
                        f"✅ Primary LLM set to **`{applied}`** · Fallback: **`{agent.fallback_model_name or 'Disabled'}`** "
                        f"for **{scope_txt}**. Existing chat history preserved!"
                    )
                    st.rerun()

        with act_col2:
            if st.session_state.get("llm_scope") == "session":
                if st.button("↩️ Revert to App-Wide Default", key="revert_llm_global", use_container_width=True):
                    gcfg = get_global_llm_config()
                    st.session_state.llm_scope = "global"
                    st.session_state.llm_session_api_key = ""
                    st.session_state.llm_api_base = ""
                    st.session_state.llm_fallback_model = gcfg.get("fallback_model_name", "")
                    st.session_state.llm_fallback_api_key = ""
                    st.session_state.synced_global_llm_version = gcfg["version"]
                    agent.switch_model(
                        model_name=gcfg["model_name"],
                        api_key=gcfg["api_key"] or None,
                        api_base=gcfg["api_base"] or None,
                        fallback_model_name=gcfg.get("fallback_model_name") or None,
                        fallback_api_key=gcfg.get("fallback_api_key") or None,
                    )
                    st.rerun()

    st.divider()

    # Admin: Live Policy Update & Incremental Re-Indexing Panel
    with st.expander("⚙️ Admin: Edit / Add Policy & Live Re-Index (Incremental Re-Chunking)", expanded=False):
        st.caption(
            "Update an existing policy or add a new document directly from the UI. "
            "SmartDesk AI atomically updates `kb_entries.json`, removes stale chunks, re-chunks & re-embeds "
            "**only** the changed policy in ChromaDB, refreshes BM25, and hot-reloads the live agent with zero downtime."
        )

        admin_mode = st.radio(
            "Action",
            ["✏️ Edit Existing Policy", "➕ Add New Policy"],
            horizontal=True,
            key="kb_admin_mode",
        )

        domain_options = ["IT Support", "HR Policies", "Onboarding", "Payroll & Compensation"]

        if admin_mode == "✏️ Edit Existing Policy" and kb_entries:
            policy_labels = [f"{e['id']} · {e['title']}" for e in kb_entries]
            selected_lbl = st.selectbox("Select Policy to Edit", policy_labels, key="kb_edit_select")
            selected_idx = policy_labels.index(selected_lbl)
            target_entry = kb_entries[selected_idx]

            with st.form(key=f"kb_edit_form_{target_entry['id']}"):
                e_col1, e_col2 = st.columns([1.2, 2.8])
                with e_col1:
                    edit_id = st.text_input("Policy ID", value=target_entry["id"], disabled=True)
                    edit_domain = st.selectbox(
                        "Domain",
                        domain_options,
                        index=domain_options.index(target_entry["domain"]) if target_entry["domain"] in domain_options else 0,
                    )
                    edit_category = st.text_input("Category", value=target_entry["category"])
                with e_col2:
                    edit_title = st.text_input("Title", value=target_entry["title"])
                    edit_keywords = st.text_input(
                        "Keywords (comma-separated)",
                        value=", ".join(target_entry.get("keywords", [])),
                    )
                edit_roles = st.multiselect(
                    "Allowed SSO Roles (Pre-Retrieval RBAC)",
                    list(VALID_ROLES),
                    default=normalize_allowed_roles(target_entry.get("allowed_roles")),
                    format_func=lambda r: ROLE_LABELS.get(r, r),
                )
                edit_content = st.text_area("Authoritative Policy Content", value=target_entry["content"], height=160)
                edit_questions = st.text_area(
                    "Sample Employee Questions (one per line)",
                    value="\n".join(target_entry.get("sample_questions", [])),
                    height=85,
                )

                save_edit = st.form_submit_button("💾 Save & Re-Chunk / Re-Index Now", type="primary")
                if save_edit:
                    updated_entry = {
                        "id": target_entry["id"],
                        "domain": edit_domain,
                        "category": edit_category.strip() or target_entry["category"],
                        "title": edit_title.strip() or target_entry["title"],
                        "allowed_roles": normalize_allowed_roles(edit_roles),
                        "keywords": [k.strip() for k in edit_keywords.split(",") if k.strip()],
                        "content": edit_content.strip(),
                        "sample_questions": [q.strip() for q in edit_questions.splitlines() if q.strip()],
                    }
                    with st.spinner(f"Re-chunking & re-indexing {updated_entry['id']} into ChromaDB + BM25..."):
                        stats = retriever.indexer.upsert_document(updated_entry)
                        retriever.reload_indexes()
                        load_kb_entries.clear()
                    st.success(
                        f"✅ Updated **{stats['doc_id']}** · Re-chunked into **{stats['chunks_reindexed']} chunks** "
                        f"(`{', '.join(stats['chunk_ids'])}`) · Hot-reloaded **{stats['total_documents']} policies / "
                        f"{stats['total_chunks']} chunks** in **{stats['elapsed_ms']} ms**. "
                        "Ask Tab 1 now to see the updated answer live!"
                    )
        else:
            with st.form(key="kb_add_form", clear_on_submit=True):
                a_col1, a_col2 = st.columns([1.2, 2.8])
                with a_col1:
                    new_id = st.text_input("New Policy ID", placeholder="e.g., IT-18 or HR-18")
                    new_domain = st.selectbox("Domain", domain_options, key="new_pol_domain")
                    new_category = st.text_input("Category", placeholder="e.g., AI Tools & Productivity")
                with a_col2:
                    new_title = st.text_input("Title", placeholder="e.g., Generative AI Coding Assistant Guidelines")
                    new_keywords = st.text_input("Keywords (comma-separated)", placeholder="copilot, ai tools, code assistant")
                new_roles = st.multiselect(
                    "Allowed SSO Roles (Pre-Retrieval RBAC)",
                    list(VALID_ROLES),
                    default=list(VALID_ROLES),
                    format_func=lambda r: ROLE_LABELS.get(r, r),
                )
                new_content = st.text_area(
                    "Authoritative Policy Content",
                    placeholder="Write the complete operational rules, caps, URLs, and approval steps...",
                    height=150,
                )
                new_questions = st.text_area(
                    "Sample Employee Questions (one per line)",
                    placeholder="Can I use AI coding assistants?\nHow do I request a Copilot license?",
                    height=85,
                )

                save_new = st.form_submit_button("➕ Add Policy & Index Immediately", type="primary")
                if save_new:
                    if not new_id.strip() or not new_title.strip() or not new_content.strip():
                        st.error("Policy ID, Title, and Policy Content are required.")
                    else:
                        new_entry = {
                            "id": new_id.strip().upper(),
                            "domain": new_domain,
                            "category": new_category.strip() or "General",
                            "title": new_title.strip(),
                            "allowed_roles": normalize_allowed_roles(new_roles),
                            "keywords": [k.strip() for k in new_keywords.split(",") if k.strip()],
                            "content": new_content.strip(),
                            "sample_questions": [q.strip() for q in new_questions.splitlines() if q.strip()],
                        }
                        with st.spinner(f"Chunking & indexing {new_entry['id']} into ChromaDB + BM25..."):
                            stats = retriever.indexer.upsert_document(new_entry)
                            retriever.reload_indexes()
                            load_kb_entries.clear()
                        st.success(
                            f"✅ {stats['action'].title()} **{stats['doc_id']}** · Created **{stats['chunks_reindexed']} chunks** "
                            f"(`{', '.join(stats['chunk_ids'])}`) · Live KB now has **{stats['total_documents']} policies / "
                            f"{stats['total_chunks']} chunks** (indexed in **{stats['elapsed_ms']} ms**)."
                        )

        st.markdown("---")
        if st.button("🔄 Full Re-Index All Policies (Rebuild ChromaDB + BM25)", key="kb_full_reindex"):
            with st.spinner("Running full re-chunking & re-indexing across all policies..."):
                doc_cnt, chunk_cnt = retriever.indexer.build_indexes()
                retriever.reload_indexes()
                load_kb_entries.clear()
            st.success(f"✅ Full re-index complete: **{doc_cnt} policies** compiled into **{chunk_cnt} chunks**.")

    st.divider()

    # Browse all policies
    st.markdown(f"#### 📖 Policy Directory ({len(kb_entries)} Indexed Policies)")
    domains = ["All"] + sorted({e["domain"] for e in kb_entries})
    d_col1, d_col2 = st.columns([1.5, 3])
    with d_col1:
        selected_domain = st.selectbox("Filter by Domain", domains)
    with d_col2:
        kb_keyword = st.text_input("Search policy titles or keywords", placeholder="e.g., VPN, 401(k), Concur, PTO...")

    kw_low = kb_keyword.strip().lower()
    matching_policies = [
        e
        for e in kb_entries
        if (selected_domain == "All" or e["domain"] == selected_domain)
        and (
            not kw_low
            or kw_low in e["title"].lower()
            or kw_low in e["id"].lower()
            or kw_low in e["content"].lower()
            or any(kw_low in k.lower() for k in e.get("keywords", []))
        )
    ]

    st.caption(f"Showing {len(matching_policies)} of {len(kb_entries)} policies")
    for entry in matching_policies:
        entry_roles = normalize_allowed_roles(entry.get("allowed_roles"))
        is_restr = set(entry_roles) != set(VALID_ROLES)
        role_badge = f" · 🔒 Restricted ({', '.join(entry_roles)})" if is_restr else ""
        with st.expander(f"**{entry['id']}** · {entry['title']}  — _{entry['domain']}_{role_badge}"):
            st.caption(
                f"Category: {entry['category']} · Allowed Roles: `{', '.join(entry_roles)}` · "
                f"Keywords: {', '.join(entry.get('keywords', []))}"
            )
            st.write(entry["content"])
            if entry.get("sample_questions"):
                st.markdown("**Sample Employee Questions:**")
                for sq in entry["sample_questions"]:
                    st.markdown(f"- *{sq}*")

    st.divider()

    # Deliberate Escalation Gaps Reference
    with st.expander(f"🚨 Engineered Deliberate Knowledge Gaps ({len(deliberate_gaps)} Escalation Scenarios)", expanded=False):
        st.caption(
            "These scenarios are intentionally excluded from the policy base to verify zero-hallucination "
            "detection and deterministic escalation into Human-in-the-Loop ticket creation."
        )
        for gap in deliberate_gaps:
            st.markdown(
                f"**{gap.get('gap_id', '')} · {gap.get('category', 'Gap')}** "
                f"→ Escalate to `{gap.get('expected_category', gap.get('domain', 'Support'))}` "
                f"(Default Priority: `{gap.get('expected_priority', 'Medium')}`)"
            )
            if gap.get("reason"):
                st.caption(gap["reason"])
            triggers = gap.get("trigger_queries") or []
            if triggers:
                st.markdown("Sample trigger queries: " + " · ".join(f'*"{q}"*' for q in triggers))
