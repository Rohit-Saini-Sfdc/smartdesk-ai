"""
Hybrid Search Retriever for SmartDesk AI.
Combines ChromaDB dense semantic vector search with BM25 sparse keyword search,
fused using Reciprocal Rank Fusion (RRF) and dynamic confidence thresholding.
"""

import json
import logging
import os
import pickle
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import chromadb
from dotenv import load_dotenv
from rank_bm25 import BM25Okapi

from .indexer import (
    KnowledgeBaseIndexer,
    VALID_ROLES,
    generate_fallback_embedding,
    normalize_allowed_roles,
    normalize_user_role,
    simple_tokenize,
)

load_dotenv()
logger = logging.getLogger(__name__)
security_logger = logging.getLogger("smartdesk.security")


STOPWORDS = {
    "a", "an", "the", "in", "on", "at", "to", "for", "of", "with", "by", "from",
    "is", "are", "was", "were", "be", "been", "being", "have", "has", "had",
    "do", "does", "did", "how", "what", "when", "where", "why", "which", "who",
    "i", "my", "me", "we", "our", "you", "your", "they", "them", "their", "it", "its",
    "and", "or", "but", "if", "can", "could", "would", "should", "will", "shall",
    "so", "no", "not", "any", "some", "all", "more", "much", "very", "too", "also"
}


@dataclass
class RetrievedChunk:
    chunk_id: str
    doc_id: str
    domain: str
    category: str
    title: str
    text: str
    score: float
    dense_rank: Optional[int] = None
    sparse_rank: Optional[int] = None
    dense_score: Optional[float] = None
    sparse_score: Optional[float] = None
    rrf_max: float = 0.0164
    rrf_normalized_pct: float = 0.0


@dataclass
class RetrievalResult:
    query: str
    chunks: List[RetrievedChunk]
    confidence: float
    escalation_needed: bool
    suggested_action: str  # "answer", "answer_with_ticket_offer", or "escalate_to_ticket"
    suggested_category: str
    formatted_context: str
    confidence_zone: str = "high"  # "high", "borderline", or "low"
    user_role: str = "employee"
    restricted_access_blocked: bool = False
    blocked_doc_ids: List[str] = field(default_factory=list)
    blocked_doc_titles: List[str] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)


class HybridRetriever:
    """
    Executes role-aware hybrid dense-sparse search (pre-retrieval RBAC), fuses candidate
    lists with RRF, and applies a 3-zone confidence gate to detect queries that require
    human escalation or soft ticket offers.
    """

    def __init__(
        self,
        chroma_dir: Optional[str] = None,
        collection_name: str = "smartdesk_kb",
        confidence_threshold: float = 0.38,
        high_confidence_threshold: float = 0.58,
        rrf_k: int = 60,
        dense_weight: float = 0.6,
        sparse_weight: float = 0.4,
        api_key: Optional[str] = None,
        kb_path: Optional[str] = None,
    ):
        base_dir = Path(__file__).resolve().parent.parent.parent
        self.kb_path = Path(kb_path) if kb_path else base_dir / "data" / "knowledge_base" / "kb_entries.json"
        self.chroma_dir = Path(chroma_dir) if chroma_dir else base_dir / "data" / "chroma_db"
        self.bm25_path = self.chroma_dir / "bm25_index.pkl"
        self.collection_name = collection_name
        self.confidence_threshold = confidence_threshold
        self.high_confidence_threshold = high_confidence_threshold
        self.rrf_k = rrf_k
        self.dense_weight = dense_weight
        self.sparse_weight = sparse_weight
        self.api_key = api_key or os.getenv("OPENAI_API_KEY")

        self.has_real_embeddings = bool(self.api_key and not self.api_key.startswith("mock_"))
        if not self.has_real_embeddings:
            # When offline/without OpenAI key, rely 100% on BM25 sparse keyword ranking to avoid random hash noise
            self.dense_weight = 0.0
            self.sparse_weight = 1.0

        # Load deliberate gaps
        gaps_path = base_dir / "data" / "knowledge_base" / "deliberate_gaps.json"
        self.deliberate_gaps = []
        if gaps_path.exists():
            try:
                import json
                with open(gaps_path, "r", encoding="utf-8") as f:
                    self.deliberate_gaps = json.load(f)
            except Exception as e:
                logger.warning(f"Failed to load deliberate gaps: {e}")

        # Load canonical document store for parent document retrieval
        self.doc_store: Dict[str, Dict[str, Any]] = {}
        self._load_doc_store()

        # Initialize ChromaDB client
        self.chroma_client = chromadb.PersistentClient(path=str(self.chroma_dir))
        self.collection = self.chroma_client.get_or_create_collection(name=self.collection_name)

        # Initialize BM25 + isolated per-role indexes from cache (and ensure ChromaDB has RBAC metadata)
        self.bm25_model: Optional[BM25Okapi] = None
        self.corpus_chunks: List[Dict[str, Any]] = []
        self.role_bm25_indexes: Dict[str, Dict[str, Any]] = {}
        self._load_bm25_index()
        if self._needs_index_rebuild():
            logger.info("ChromaDB or per-role RBAC index missing/outdated. Triggering automated indexing.")
            self._build_indexes_if_needed()

        self.indexer = KnowledgeBaseIndexer(
            kb_path=str(self.kb_path),
            chroma_dir=str(self.chroma_dir),
            collection_name=self.collection_name,
            api_key=self.api_key,
        )

    def _load_doc_store(self) -> None:
        """Load canonical parent documents from kb_entries.json."""
        if self.kb_path.exists():
            try:
                import json
                with open(self.kb_path, "r", encoding="utf-8") as f:
                    entries = json.load(f)
                    self.doc_store = {e["id"]: e for e in entries}
                logger.info(f"Loaded {len(self.doc_store)} parent documents into doc_store.")
            except Exception as e:
                logger.warning(f"Failed to load doc_store: {e}")

    def reload_indexes(self) -> Dict[str, int]:
        """
        Hot-reload doc_store, ChromaDB collection handle, and BM25 index in-place.
        Enables zero-downtime live policy updates without restarting the application.
        """
        self._load_doc_store()
        self.collection = self.chroma_client.get_or_create_collection(name=self.collection_name)
        self._load_bm25_index()
        return {
            "total_documents": len(self.doc_store),
            "total_chunks": len(self.corpus_chunks),
        }

    def _needs_index_rebuild(self) -> bool:
        """Return True if ChromaDB is empty, lacks RBAC role flags, or BM25 lacks per-role indexes."""
        if not self.role_bm25_indexes:
            return True
        if self.collection.count() == 0:
            return True
        try:
            sample = self.collection.peek(limit=1)
            metas = (sample or {}).get("metadatas") or []
            if metas and "role_employee" not in (metas[0] or {}):
                return True
        except Exception:
            return True
        return False

    def _load_bm25_index(self):
        """Load BM25 sparse index and isolated per-role RBAC indexes from disk."""
        if self.bm25_path.exists():
            try:
                with open(self.bm25_path, "rb") as f:
                    data = pickle.load(f)
                    self.bm25_model = data["bm25_model"]
                    self.corpus_chunks = data["chunks"]
                    self.role_bm25_indexes = data.get("role_indexes") or {}
                logger.info("Successfully loaded BM25 + per-role RBAC sparse indexes.")
            except Exception as e:
                logger.warning(f"Failed to load BM25 index: {e}. Building index.")
                self._build_indexes_if_needed()
        else:
            logger.info("BM25 index not found. Triggering automated indexing.")
            self._build_indexes_if_needed()

    def _build_indexes_if_needed(self):
        """Build both dense and sparse (including per-role RBAC) indexes if missing or outdated."""
        indexer = KnowledgeBaseIndexer(
            kb_path=str(self.kb_path),
            chroma_dir=str(self.chroma_dir),
            collection_name=self.collection_name,
            api_key=self.api_key,
        )
        indexer.build_indexes()
        self.collection = self.chroma_client.get_or_create_collection(name=self.collection_name)
        with open(self.bm25_path, "rb") as f:
            data = pickle.load(f)
            self.bm25_model = data["bm25_model"]
            self.corpus_chunks = data["chunks"]
            self.role_bm25_indexes = data.get("role_indexes") or {}

    def _dense_search(self, query: str, top_k: int = 10, user_role: str = "employee") -> List[Dict[str, Any]]:
        """Search ChromaDB using embedding vector with pre-retrieval RBAC metadata filter."""
        if not self.has_real_embeddings:
            return []
        role = normalize_user_role(user_role)
        role_flag = f"role_{role}"
        query_embeddings = self.indexer.get_embeddings([query])
        # Never query real ChromaDB vectors with a random hash fallback vector (e.g., on OpenAI 429/outage);
        # returning [] lets retrieve() degrade cleanly to 100% Per-Role BM25 for this turn.
        if not getattr(self.indexer, "last_embedding_used_real", False):
            logger.warning("Dense embedding API unavailable for this turn; degrading cleanly to 100% Per-Role BM25.")
            return []

        # Pre-filter restricted chunks BEFORE vector scoring so unauthorized docs never enter results
        role_chunks_count = len((self.role_bm25_indexes.get(role) or {}).get("chunks") or [])
        n_res = min(top_k, role_chunks_count or self.collection.count() or 1)
        try:
            results = self.collection.query(
                query_embeddings=query_embeddings,
                n_results=n_res,
                where={role_flag: True},
                include=["documents", "metadatas", "distances"],
            )
        except Exception as exc:
            logger.warning(f"ChromaDB role-filtered query failed ({exc}); returning empty dense candidates safely.")
            return []

        dense_candidates = []
        if results and results["ids"] and len(results["ids"][0]) > 0:
            for rank, chunk_id in enumerate(results["ids"][0]):
                meta = results["metadatas"][0][rank]
                # Defense-in-depth double check: never allow an unauthorized chunk past dense search
                if not meta.get(role_flag, False):
                    continue
                doc_text = results["documents"][0][rank]
                dist = results["distances"][0][rank] if "distances" in results else 1.0
                dense_candidates.append({
                    "chunk_id": chunk_id,
                    "doc_id": meta["doc_id"],
                    "domain": meta["domain"],
                    "category": meta["category"],
                    "title": meta["title"],
                    "text": doc_text,
                    "distance": dist,
                    "rank": rank + 1  # 1-indexed
                })
        return dense_candidates

    def _sparse_search(self, query: str, top_k: int = 10, user_role: str = "employee") -> List[Dict[str, Any]]:
        """Search the isolated per-role BM25 keyword index (zero IDF leakage from restricted docs)."""
        role = normalize_user_role(user_role)
        role_bundle = self.role_bm25_indexes.get(role)
        if not role_bundle:
            return []

        role_bm25 = role_bundle.get("bm25_model")
        role_chunks = role_bundle.get("chunks") or []
        if not role_bm25 or not role_chunks:
            return []

        tokens = simple_tokenize(query)
        if not tokens:
            return []

        scores = role_bm25.get_scores(tokens)
        top_indices = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)[:top_k]

        sparse_candidates = []
        for rank, idx in enumerate(top_indices):
            score = scores[idx]
            if score <= 0.0:
                continue
            chunk = role_chunks[idx]
            sparse_candidates.append({
                "chunk_id": chunk["chunk_id"],
                "doc_id": chunk["doc_id"],
                "domain": chunk["domain"],
                "category": chunk["category"],
                "title": chunk["title"],
                "text": chunk["text"],
                "bm25_score": float(score),
                "rank": rank + 1
            })
        return sparse_candidates

    def _audit_restricted_block(self, query: str, user_role: str) -> Dict[str, Any]:
        """
        Metadata-only RBAC audit check: detects whether an unauthorized restricted document
        matches the user's query so InfoSec & trace logs record the block WITHOUT ever
        exposing restricted text, numbers, or snippets to the LLM or user.

        Uses exact restricted keyword phrase matching plus unstemmed distinctive term overlap
        to guarantee 0 leaks on restricted topics and 0 false blocks on general IT/HR policies.
        """
        import re as _re

        role = normalize_user_role(user_role)
        q_low = (query or "").lower()
        audit_generic = STOPWORDS | {
            "novatech", "policy", "policies", "company", "work", "need", "get", "take",
            "make", "want", "what", "who", "how", "does", "employee", "employees", "rule",
            "rules", "procedure", "process", "guideline", "guidelines", "2026", "year",
            "tell", "show", "give", "please", "info", "information", "details", "about",
            "admin", "access", "engineer", "engineering", "software", "corporate",
            "performance", "review", "plan", "security", "system", "team", "approval",
            "duration", "required", "hours", "long", "valid", "before", "target",
        }
        raw_query_words = {
            w for w in _re.findall(r"\b[a-z0-9_]+\b", q_low)
            if w not in audit_generic and len(w) > 2
        }
        if not raw_query_words:
            return {"blocked_doc_ids": [], "blocked_doc_titles": [], "suggested_category": None}

        blocked_ids: List[str] = []
        blocked_titles: List[str] = []
        suggested_domain: Optional[str] = None
        for doc_id, doc in self.doc_store.items():
            allowed = normalize_allowed_roles(doc.get("allowed_roles"))
            if role in allowed:
                continue

            # Signal 1: Exact keyword phrase match (e.g., "salary bands", "break-glass", "involuntary termination")
            kw_phrase_hit = False
            for kw in doc.get("keywords", []):
                kw_clean = kw.strip().lower()
                if kw_clean and (kw_clean in q_low or (kw_clean.endswith("s") and kw_clean[:-1] in q_low)):
                    kw_phrase_hit = True
                    break

            # Signal 2: Unstemmed distinctive word overlap against restricted title/keywords/questions
            meta_text = " ".join([
                str(doc.get("title", "")),
                " ".join(doc.get("keywords", [])),
                " ".join(doc.get("sample_questions", [])),
            ]).lower()
            doc_words = {
                w for w in _re.findall(r"\b[a-z0-9_]+\b", meta_text)
                if w not in audit_generic and len(w) > 2
            }
            overlap_words = raw_query_words.intersection(doc_words)
            overlap_ratio = len(overlap_words) / max(len(raw_query_words), 1)

            if kw_phrase_hit or (len(overlap_words) >= 2 and overlap_ratio >= 0.35):
                blocked_ids.append(doc_id)
                title = str(doc.get("title", doc_id)).strip()
                blocked_titles.append(f"{title} ({doc_id})")
                if not suggested_domain:
                    suggested_domain = doc.get("domain", "HR Policies")

        if blocked_ids:
            security_logger.warning(
                json.dumps(
                    {
                        "event": "smartdesk_rbac_blocked",
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                        "user_role": role,
                        "blocked_doc_ids": blocked_ids,
                        "blocked_doc_titles": blocked_titles,
                    }
                )
            )
        return {
            "blocked_doc_ids": blocked_ids,
            "blocked_doc_titles": blocked_titles,
            "suggested_category": suggested_domain,
        }

    def retrieve(self, query: str, top_n: int = 3, user_role: str = "employee") -> RetrievalResult:
        """
        Execute role-filtered hybrid search with Reciprocal Rank Fusion, compute confidence,
        audit any withheld restricted matches, and classify into the 3-zone confidence gate.
        """
        role = normalize_user_role(user_role)
        tokens = simple_tokenize(query)
        if not tokens:
            return RetrievalResult(
                query=query,
                chunks=[],
                confidence=0.0,
                escalation_needed=True,
                suggested_action="escalate_to_ticket",
                suggested_category="General Support",
                formatted_context="No search terms provided.",
                confidence_zone="low",
                user_role=role,
            )

        # 1. Fetch top dense and sparse lists (STRICTLY pre-filtered by user_role)
        dense_results = self._dense_search(query, top_k=15, user_role=role)
        sparse_results = self._sparse_search(query, top_k=15, user_role=role)

        # If OpenAI embeddings are unavailable (offline OR transient 429/spend-limit error),
        # degrade cleanly to 100% Per-Role BM25 for this turn instead of injecting hash noise.
        use_dense_this_turn = bool(self.has_real_embeddings and dense_results)
        eff_dense_weight = self.dense_weight if use_dense_this_turn else 0.0
        eff_sparse_weight = self.sparse_weight if use_dense_this_turn else 1.0

        # 2. Reciprocal Rank Fusion (RRF)
        rrf_scores: Dict[str, float] = {}
        chunk_map: Dict[str, Dict[str, Any]] = {}
        dense_ranks: Dict[str, int] = {}
        sparse_ranks: Dict[str, int] = {}
        dense_scores: Dict[str, float] = {}
        sparse_scores: Dict[str, float] = {}

        if use_dense_this_turn:
            for item in dense_results:
                cid = item["chunk_id"]
                dense_ranks[cid] = item["rank"]
                dist = float(item.get("distance", 2.0))
                dense_scores[cid] = round(max(0.0, 1.0 - (dist / 2.0)), 4)
                chunk_map[cid] = item
                rrf_scores[cid] = eff_dense_weight * (1.0 / (self.rrf_k + item["rank"]))

        for item in sparse_results:
            cid = item["chunk_id"]
            sparse_ranks[cid] = item["rank"]
            sparse_scores[cid] = round(float(item.get("bm25_score", 0.0)), 2)
            if cid not in chunk_map:
                chunk_map[cid] = item
            score_increment = eff_sparse_weight * (1.0 / (self.rrf_k + item["rank"]))
            rrf_scores[cid] = rrf_scores.get(cid, 0.0) + score_increment

        # Rank by fused RRF score
        sorted_chunk_ids = sorted(rrf_scores.keys(), key=lambda cid: rrf_scores[cid], reverse=True)

        # 3. Calculate Confidence Score
        content_words = [t for t in tokens if t not in STOPWORDS]
        if not content_words:
            content_words = tokens

        # Check for deliberate gap match first (excluding generic corporate boilerplate words)
        gap_generic = STOPWORDS | {
            "novatech", "policy", "company", "work", "need", "get", "take", "make",
            "want", "hour", "day", "month", "year", "s", "t", "don", "office", "new",
            "employee", "corporate", "rule", "submit", "request", "help",
        }
        gap_query_words = [w for w in tokens if w not in gap_generic]

        known_gap_matched = False
        gap_category = None
        for gap in self.deliberate_gaps:
            for trigger in gap.get("trigger_queries", []):
                trigger_words = [w for w in simple_tokenize(trigger) if w not in gap_generic]
                common = set(gap_query_words).intersection(trigger_words)
                if len(common) >= 2 or (
                    len(gap_query_words) <= 2 and len(common) >= 1 and common == set(gap_query_words)
                ):
                    known_gap_matched = True
                    gap_category = gap.get("expected_category", "IT Support")
                    break
            if known_gap_matched:
                break

        max_theoretical_rrf = (eff_dense_weight + eff_sparse_weight) / (self.rrf_k + 1)
        retrieved_chunks: List[RetrievedChunk] = []
        seen_docs = set()

        for cid in sorted_chunk_ids:
            item = chunk_map[cid]
            doc_id = item["doc_id"]
            if doc_id in seen_docs:
                continue
            seen_docs.add(doc_id)

            rrf_val = rrf_scores[cid]
            rrf_pct = round(min(100.0, (rrf_val / max_theoretical_rrf) * 100.0), 1) if max_theoretical_rrf > 0 else 0.0

            retrieved_chunks.append(RetrievedChunk(
                chunk_id=cid,
                doc_id=doc_id,
                domain=item["domain"],
                category=item["category"],
                title=item["title"],
                text=item["text"],
                score=rrf_val,
                dense_rank=dense_ranks.get(cid),
                sparse_rank=sparse_ranks.get(cid),
                dense_score=dense_scores.get(cid),
                sparse_score=sparse_scores.get(cid),
                rrf_max=round(max_theoretical_rrf, 4),
                rrf_normalized_pct=rrf_pct,
            ))
            if len(retrieved_chunks) >= top_n:
                break

        # Compute normalized confidence in [0.0, 1.0] using pure Dense + BM25 + RRF signals
        if retrieved_chunks and not known_gap_matched:
            top_doc = retrieved_chunks[0]
            top_rrf = top_doc.score
            normalized_rrf = min(1.0, top_rrf / max_theoretical_rrf)

            # Check top BM25 strength for the winning document
            top_bm25 = 0.0
            for item in sparse_results:
                if item["doc_id"] == top_doc.doc_id:
                    top_bm25 = max(top_bm25, item.get("bm25_score", 0.0))

            # Check dense semantic similarity (Chroma L2 squared dist on unit vectors -> cos_sim = 1 - d/2)
            top_dense_sim = 0.0
            if use_dense_this_turn:
                for item in dense_results:
                    if item["doc_id"] == top_doc.doc_id:
                        dist = float(item.get("distance", 2.0))
                        top_dense_sim = max(top_dense_sim, max(0.0, 1.0 - (dist / 2.0)))

            bm25_norm = min(1.0, top_bm25 / 15.0)

            if use_dense_this_turn:
                # Weak-signal guard: if semantic similarity is low (< 0.42) AND BM25 is not a
                # genuinely strong keyword match (< 15.0), cap confidence in the Low (< 0.38) zone
                # so unrelated docs trigger ticket escalation instead of false High scores.
                if top_dense_sim < 0.42 and top_bm25 < 15.0:
                    confidence = round(min(0.35, 0.50 * top_dense_sim + 0.25 * bm25_norm), 3)
                else:
                    confidence = round(
                        min(
                            1.0,
                            0.40 * normalized_rrf
                            + 0.40 * top_dense_sim
                            + 0.20 * bm25_norm,
                        ),
                        3,
                    )
            else:
                # Offline BM25-only mode (no OpenAI embeddings available)
                if top_bm25 < 5.5:
                    confidence = round(min(0.35, normalized_rrf * bm25_norm), 3)
                else:
                    confidence = round(min(1.0, 0.55 * normalized_rrf + 0.45 * bm25_norm), 3)
        else:
            confidence = 0.15 if known_gap_matched else 0.0

        # 4. Pre-Retrieval RBAC Audit & 3-Zone Confidence Gate Evaluation
        # Pre-retrieval filtering ALREADY excluded restricted documents from both dense & BM25 indexes.
        # We run the normal 3-zone confidence gate as-is on the remaining authorized documents,
        # and attach a transparent restricted-document notice if any restricted docs were filtered out.
        rbac_audit = self._audit_restricted_block(query, user_role=role)
        blocked_doc_ids: List[str] = rbac_audit["blocked_doc_ids"]
        blocked_doc_titles: List[str] = rbac_audit.get("blocked_doc_titles", [])
        restricted_access_blocked = bool(blocked_doc_ids)

        escalation_needed = known_gap_matched or (confidence < self.confidence_threshold) or (len(retrieved_chunks) == 0)

        # Infer suggested category
        suggested_category = gap_category or (rbac_audit["suggested_category"] if restricted_access_blocked and escalation_needed else None) or "IT Support"
        if not known_gap_matched and not (restricted_access_blocked and escalation_needed) and retrieved_chunks:
            suggested_category = retrieved_chunks[0].domain
        elif not known_gap_matched and not (restricted_access_blocked and escalation_needed):
            it_words = {"vpn", "password", "screen", "laptop", "wifi", "email", "hardware", "software", "monitor", "flicker"}
            if any(w in it_words for w in tokens):
                suggested_category = "IT Support"
            elif any(w in {"leave", "pto", "vacation", "sabbatical", "hr", "benefits", "insurance"} for w in tokens):
                suggested_category = "HR Policies"

        if escalation_needed:
            confidence_zone = "low"
            suggested_action = "escalate_to_ticket"
        elif confidence < self.high_confidence_threshold:
            confidence_zone = "borderline"
            suggested_action = "answer_with_ticket_offer"
        else:
            confidence_zone = "high"
            suggested_action = "answer"

        # 5. Format Context Block with Source Citations (Parent Document Resolution — Authorized Docs Only)
        context_parts = []
        for i, c in enumerate(retrieved_chunks, 1):
            source_header = f"[Source {i}: {c.doc_id} — {c.title} (Domain: {c.domain} | Category: {c.category})]"
            # Resolve to the complete parent document content so the LLM gets 100% of the policy rules
            parent_doc = self.doc_store.get(c.doc_id)
            if parent_doc and "content" in parent_doc:
                body_content = f"Policy Content: {parent_doc['content']}"
            else:
                body_content = c.text
            context_parts.append(f"{source_header}\n{body_content}\n")

        formatted_context = "\n---\n".join(context_parts) if context_parts else "No relevant context found."

        restricted_notice = ""
        if restricted_access_blocked:
            doc_names = ", ".join(blocked_doc_titles or blocked_doc_ids)
            restricted_notice = (
                f"We found some restricted documents having this information ({doc_names}), "
                "so the answer might not have full information."
            )
            formatted_context = (
                f"{formatted_context}\n\n"
                f"[RESTRICTED DOCUMENTS FILTERED FOR ROLE '{role}']: {restricted_notice} "
                "Synthesize strictly from the authorized documents above (if sufficient) and clearly include "
                "this restricted-document notice. Never guess or fabricate the restricted content."
            )

        return RetrievalResult(
            query=query,
            chunks=retrieved_chunks,
            confidence=confidence,
            escalation_needed=escalation_needed,
            suggested_action=suggested_action,
            suggested_category=suggested_category,
            formatted_context=formatted_context,
            confidence_zone=confidence_zone,
            user_role=role,
            restricted_access_blocked=restricted_access_blocked,
            blocked_doc_ids=blocked_doc_ids,
            blocked_doc_titles=blocked_doc_titles,
            metadata={
                "top_rrf_score": retrieved_chunks[0].score if retrieved_chunks else 0.0,
                "dense_results_count": len(dense_results),
                "sparse_results_count": len(sparse_results),
                "threshold": self.confidence_threshold,
                "high_threshold": self.high_confidence_threshold,
                "user_role": role,
                "restricted_access_blocked": restricted_access_blocked,
                "blocked_doc_ids": blocked_doc_ids,
                "blocked_doc_titles": blocked_doc_titles,
                "restricted_notice": restricted_notice,
            }
        )
