"""CLI script to ingest Stage 5 embeddings into persistent ChromaDB (Stage 6).

Normal (idempotent upsert) run from project root:
    .\\backend\\venv\\Scripts\\python.exe backend\\scripts\\ingest_vector_store.py

Explicit collection rebuild:
    .\\backend\\venv\\Scripts\\python.exe backend\\scripts\\ingest_vector_store.py --rebuild
"""

from __future__ import annotations

import argparse
import logging
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.services.vector_store import (  # noqa: E402
    DEFAULT_BATCH_SIZE,
    DEFAULT_COLLECTION_NAME,
    DEFAULT_DISTANCE_METRIC,
    VectorStoreConfig,
    add_embeddings_to_collection,
    generate_vector_store_report,
    get_chroma_client,
    get_collection_stats,
    get_or_create_collection,
    get_record_by_id,
    load_embedding_records,
    load_model_info,
    rebuild_collection,
    sanitize_metadata,
    search_collection,
)

EMBEDDINGS_JSONL_PATH = PROJECT_ROOT / "backend" / "embeddings" / "embeddings.jsonl"
MODEL_INFO_PATH = PROJECT_ROOT / "backend" / "embeddings" / "model_info.json"
PERSIST_DIR = PROJECT_ROOT / "backend" / "vector_store" / "chroma_db"
REPORT_PATH = PROJECT_ROOT / "backend" / "vector_store" / "vector_store_report.json"


def _configure_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )


def _verify_sample_records(
    collection,
    records: list[dict],
    expected_dimension: int,
) -> dict:
    """Verify sample records match original text, metadata, and embedding dimension."""
    if not records:
        return {"status": "skipped", "reason": "No records to verify."}

    sample_indices = sorted({0, len(records) // 2, len(records) - 1})
    checks = []
    all_ok = True

    for idx in sample_indices:
        orig = records[idx]
        cid = orig["chunk_id"]
        stored = get_record_by_id(collection, cid)
        if stored is None:
            checks.append({"chunk_id": cid, "found": False})
            all_ok = False
            continue

        text_ok = stored["text"] == orig["text"]
        meta_ok = stored["metadata"] == sanitize_metadata(orig["metadata"])
        dim_ok = (
            isinstance(stored["embedding"], list)
            and len(stored["embedding"]) == expected_dimension
        )
        ok = text_ok and meta_ok and dim_ok
        if not ok:
            all_ok = False
        checks.append(
            {
                "chunk_id": cid,
                "found": True,
                "text_match": text_ok,
                "metadata_match": meta_ok,
                "dimension_match": dim_ok,
            }
        )

    # Confirm basic vector search returns the queried record as top-1.
    first = records[0]
    search_hits = search_collection(collection, first["embedding"], top_k=3)
    top_hit_match = bool(search_hits) and search_hits[0]["chunk_id"] == first["chunk_id"]
    if not top_hit_match:
        all_ok = False

    return {
        "status": "passed" if all_ok else "failed",
        "sample_checks": checks,
        "self_search_top1_match": top_hit_match,
    }


def _print_summary(report: dict, collection_stats: dict, mode: str) -> None:
    print(f"\n=== FinBase ChromaDB Ingestion Summary (Stage 6 · {mode}) ===")
    print(f"Collection name        : {report['collection_name']}")
    print(f"Persist directory      : {report['persist_directory']}")
    print(f"Distance metric        : {report['distance_metric']}")
    print(f"Embedding dimension    : {report['embedding_dimension']}")
    print(f"Batch size             : {report['batch_size']}")
    print(f"Input records          : {report['total_input_records']}")
    print(f"Existing before run    : {report['existing_records_before']}")
    print(f"Upserted records       : {report['successfully_inserted_records']}")
    print(f"Duplicates handled     : {report['duplicate_ids_handled']}")
    print(f"Final collection count : {report['total_collection_count']}")
    print(f"Failed records         : {report['failed_record_count']}")
    print(f"Sample verification    : {report['sample_retrieval_verification']['status']}")
    print(f"Duration (s)           : {report['ingestion_duration_seconds']}")
    print(f"Metadata fields        : {collection_stats['metadata_fields']}")
    print(f"Report path            : {REPORT_PATH}")
    status = "COMPLETE" if not report["errors"] and report["sample_retrieval_verification"]["status"] == "passed" else "COMPLETE WITH ISSUES"
    print(f"Status                 : {status}")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Ingest Stage 5 embeddings into persistent ChromaDB."
    )
    parser.add_argument(
        "--rebuild",
        action="store_true",
        help="Explicitly delete and recreate the collection before reinserting all records.",
    )
    args = parser.parse_args()

    _configure_logging()
    start_time = time.perf_counter()

    try:
        model_info = load_model_info(MODEL_INFO_PATH)
        records, load_errors = load_embedding_records(EMBEDDINGS_JSONL_PATH)
    except (FileNotFoundError, ValueError) as exc:
        logging.error("%s", exc)
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    expected_dim = int(model_info["embedding_dimension"])
    distance_metric = model_info.get("intended_distance_metric", DEFAULT_DISTANCE_METRIC)

    config = VectorStoreConfig(
        persist_directory=str(PERSIST_DIR),
        collection_name=DEFAULT_COLLECTION_NAME,
        distance_metric=distance_metric,
        batch_size=DEFAULT_BATCH_SIZE,
    )

    try:
        client = get_chroma_client(config.persist_directory)
        if args.rebuild:
            mode = "REBUILD"
            collection, ingestion_stats = rebuild_collection(
                records=records,
                client=client,
                configuration=config,
                expected_dimension=expected_dim,
            )
        else:
            mode = "UPSERT"
            collection = get_or_create_collection(
                client=client,
                collection_name=config.collection_name,
                distance_metric=config.distance_metric,
            )
            ingestion_stats = add_embeddings_to_collection(
                records=records,
                collection=collection,
                batch_size=config.batch_size,
                expected_dimension=expected_dim,
            )
    except Exception as exc:
        logging.exception("ChromaDB ingestion failed: %s", exc)
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    warnings: list[str] = []
    if ingestion_stats["final_collection_count"] < ingestion_stats["unique_valid_count"]:
        warnings.append(
            f"Collection count ({ingestion_stats['final_collection_count']}) is less than "
            f"unique valid input records ({ingestion_stats['unique_valid_count']})."
        )

    sample_verification = _verify_sample_records(collection, records, expected_dim)
    collection_stats = get_collection_stats(collection)
    duration = time.perf_counter() - start_time

    report = generate_vector_store_report(
        report_path=REPORT_PATH,
        configuration=config,
        ingestion_stats=ingestion_stats,
        duration_seconds=duration,
        sample_verification=sample_verification,
        load_errors=load_errors,
        warnings=warnings,
    )

    _print_summary(report, collection_stats, mode)
    ok = (
        not report["errors"]
        and sample_verification["status"] == "passed"
        and ingestion_stats["final_collection_count"] == ingestion_stats["unique_valid_count"]
    )
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
