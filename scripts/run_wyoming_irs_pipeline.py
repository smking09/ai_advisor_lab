"""CLI runner for the 7-step Wyoming LLC + IRS EIN/Taxation RAG pipeline.

Usage:
    python scripts/run_wyoming_irs_pipeline.py --step all
    python scripts/run_wyoming_irs_pipeline.py --step collect
    python scripts/run_wyoming_irs_pipeline.py --step generate --count 12 --questions 5
    python scripts/run_wyoming_irs_pipeline.py --step ingest
    python scripts/run_wyoming_irs_pipeline.py --step test
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.db import db_close  # noqa: E402
from app.services.knowledge_pipeline import (  # noqa: E402
    collect_official_sources,
    generate_knowledge_documents,
    generate_synthetic_questions,
    ingest_jsonl_to_pgvector,
    load_jsonl,
    save_jsonl,
    test_rag_with_questions,
)


def main() -> None:
    parser = argparse.ArgumentParser(description="Build & evaluate Wyoming LLC + IRS RAG knowledge base")
    parser.add_argument(
        "--step",
        choices=["all", "collect", "generate", "ingest", "test"],
        default="all",
        help="Pipeline step to run (default: all)",
    )
    parser.add_argument("--count", type=int, default=12, help="Number of knowledge docs to generate (10-20)")
    parser.add_argument("--questions", type=int, default=5, help="Extra synthetic customer questions to generate")
    parser.add_argument("--no-live-fetch", action="store_true", help="Skip live HTTP fetch and use fallback/local files")
    parser.add_argument("--no-llm-gen", action="store_true", help="Skip LLM synthesis and build directly from sources")
    parser.add_argument("--retrieve-only", action="store_true", help="Test retrieval recall without generating LLM answers")
    args = parser.parse_args()

    data_dir = ROOT / "data"
    raw_dir = data_dir / "raw_sources"
    raw_sources_jsonl = data_dir / "raw_sources.jsonl"
    knowledge_jsonl = data_dir / "wyoming_irs_knowledge.jsonl"
    questions_jsonl = data_dir / "eval_questions.jsonl"
    report_json = data_dir / "eval_results.json"

    try:
        if args.step in ("all", "collect"):
            print("[Step 1-2] Collecting official Wyoming LLC & IRS EIN/taxation sources...")
            sources = collect_official_sources(
                raw_dir=raw_dir,
                output_jsonl=raw_sources_jsonl,
                live_fetch=not args.no_live_fetch,
            )
            for s in sources:
                print(f"  - {s['source_id']} ({s['fetch_status']}): {s['url']}")

        if args.step in ("all", "generate"):
            sources = load_jsonl(raw_sources_jsonl)
            print(f"[Step 3] Generating {args.count} structured knowledge documents...")
            docs = generate_knowledge_documents(sources, count=args.count, use_llm=not args.no_llm_gen)
            save_jsonl(docs, knowledge_jsonl)
            print(f"  -> Saved {len(docs)} documents to {knowledge_jsonl}")

            print("[Step 4-5] Generating realistic customer & edge-case test questions (JSONL)...")
            questions = generate_synthetic_questions(docs, extra_count=args.questions, use_llm=not args.no_llm_gen)
            save_jsonl(questions, questions_jsonl)
            print(f"  -> Saved {len(questions)} questions to {questions_jsonl}")

        if args.step in ("all", "ingest"):
            print("[Step 6] Chunking JSONL documents & storing embeddings in PostgreSQL + pgvector...")
            stats = ingest_jsonl_to_pgvector(knowledge_jsonl)
            print(f"  -> Ingested {stats['documents']} docs / {stats['chunks']} chunks (pgvector={stats['pgvector_enabled']})")

        if args.step in ("all", "test"):
            print("[Step 7] Testing RAG system against customer & edge-case questions...")
            report = test_rag_with_questions(
                questions_jsonl=questions_jsonl,
                generate_answers=not args.retrieve_only,
                output_report=report_json,
            )
            print(
                f"  -> Total: {report['total_questions']} | "
                f"Retrieval Hit Rate: {report['retrieval_hit_rate']:.1%} | "
                f"Keyword Pass Rate: {report['keyword_pass_rate']:.1%} | "
                f"pgvector={report['pgvector_enabled']}"
            )
            for r in report["results"]:
                status = "PASS" if (r["doc_hit"] and r["keyword_pass"]) else "CHECK"
                print(
                    f"  [{status}] {r['id']} (doc_hit={r['doc_hit']}, kw_pass={r['keyword_pass']}) "
                    f"-> hits={r['retrieved_doc_ids'][:3]}"
                )
            print(f"  -> Full report saved to {report_json}")
    finally:
        db_close()


if __name__ == "__main__":
    main()
