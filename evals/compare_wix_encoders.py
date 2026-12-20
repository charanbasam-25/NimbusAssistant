"""Compare pinned encoders on a shared diagnostic Wix article pool."""

import argparse
import hashlib
import json
import random
from pathlib import Path
from time import perf_counter

import numpy as np
import psycopg
from compare_wix_embedding_inputs import prepare
from compare_wix_selection import percentile
from nimbus_api.config import database_url
from nimbus_api.dense import embed, model_spec
from nimbus_api.pii import mask_pii
from run_retrieval_v2 import ROOT, load_cases, score, wix_coverage

MODEL = "BAAI/bge-small-en-v1.5"
REVISION = "5c38ec7c405ec4b44b94cc5a9bb96e735b38267a"
QUERY_PREFIX = "Represent this sentence for searching relevant passages: "
SAMPLE_SIZE = 40
SEED = 19


def ranked_articles(vectors, query, paths):
    scores = vectors @ query
    rankings = np.argsort(-scores, kind="stable")[:40]
    return list(dict.fromkeys(paths[index] for index in rankings))


def normalize(vectors):
    array = np.asarray(vectors, dtype=np.float32)
    norms = np.linalg.norm(array, axis=-1, keepdims=True)
    if not np.isfinite(array).all() or np.any(norms == 0):
        raise ValueError("Encoder returned an unusable vector")
    return array / norms


def shadow_vectors(model, texts, output):
    checksum = hashlib.sha256()
    for text in texts:
        checksum.update(hashlib.sha256(text.encode("utf-8")).digest())
    identity = {"model": MODEL, "revision": REVISION, "checksum": checksum.hexdigest()}
    path = output / "shadow-vectors.npy"
    manifest = output / "shadow-config.json"
    if (
        path.exists()
        and manifest.exists()
        and json.loads(manifest.read_text(encoding="utf-8")) == identity
    ):
        return np.load(path, mmap_mode="r")
    dimensions = model.get_sentence_embedding_dimension()
    pending = output / "shadow-vectors.partial.npy"
    matrix = np.lib.format.open_memmap(
        pending, mode="w+", dtype=np.float32, shape=(len(texts), dimensions)
    )
    for start in range(0, len(texts), 480):
        batch = list(texts[start : start + 480])
        matrix[start : start + len(batch)] = model.encode(
            batch, batch_size=24, show_progress_bar=False, normalize_embeddings=True
        )
        print(f"Encoded shadow passages {start + len(batch)}/{len(texts)}", flush=True)
    matrix.flush()
    del matrix
    pending.replace(path)
    manifest.write_text(json.dumps(identity, indent=2) + "\n", encoding="utf-8")
    return np.load(path, mmap_mode="r")


def incumbent_query(case):
    query = mask_pii(case.question).text
    started = perf_counter()
    vector = embed([query])[0]
    return query, vector, (perf_counter() - started) * 1000


def main():
    import torch
    from sentence_transformers import SentenceTransformer

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--full-corpus", action="store_true")
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    torch.set_num_threads(2)
    torch.set_num_interop_threads(1)
    model = SentenceTransformer(
        MODEL, revision=REVISION, device="cpu", local_files_only=True
    )
    spec = model_spec()
    _, _, _, entry, synthetic = load_cases(ROOT, "synthetic")
    _, _, _, verification_entry, simulated = load_cases(ROOT, "simulated")
    if entry["revision"] != verification_entry["revision"]:
        raise ValueError("Wix cohorts are not pinned to the same snapshot")
    if args.full_corpus:
        cohorts = {
            "development": random.Random(SEED).sample(synthetic, 200),
            "simulated": simulated,
        }
    else:
        cohorts = {
            key: random.Random(SEED).sample(source, SAMPLE_SIZE)
            for key, source in (("development", synthetic), ("simulated", simulated))
        }
    with psycopg.connect(database_url()) as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        corpus, searchable = wix_coverage(
            db,
            entry["revision"],
            entry["files"]["wix_kb_corpus/wix_kb_corpus.jsonl"]["rows"],
        )
        if args.full_corpus:
            ids, queries = searchable, {}
        else:
            ids, queries = prepare(db, cohorts, spec, 40, corpus)
        chunks = db.execute(
            """
            SELECT d.source_path, c.embedding_input, c.embedding::text
            FROM documents d JOIN chunks c ON d.id = c.document_id AND d.tenant_id = c.tenant_id
            WHERE d.tenant_id = 'wix' AND d.audience = 'public' AND d.region = 'global'
              AND d.source_path = ANY(%s) AND NOT c.flagged AND d.source_commit = %s
            ORDER BY d.source_path, c.ordinal, c.id
            """,
            (sorted(ids), entry["revision"]),
        ).fetchall()
    paths, texts, m3_vectors = zip(*chunks, strict=True)
    if set(paths) != ids or model_spec() != spec:
        raise ValueError("Encoder pilot pool does not match the Wix snapshot")
    lengths = [
        len(ids)
        for ids in model.tokenizer(list(texts), truncation=False, verbose=False)[
            "input_ids"
        ]
    ]
    started = perf_counter()
    if args.full_corpus:
        alternate = shadow_vectors(model, texts, args.output_dir)
    else:
        alternate = model.encode(
            list(texts),
            batch_size=24,
            show_progress_bar=False,
            normalize_embeddings=True,
        )
    index_ms = (perf_counter() - started) * 1000
    baseline = normalize(
        np.stack(
            [
                np.fromstring(value[1:-1], sep=",", dtype=np.float32)
                for value in m3_vectors
            ]
        )
    )
    if not np.isfinite(alternate).all():
        raise ValueError("Alternate encoder vectors are nonfinite")
    summary = {
        "wix_revision": entry["revision"],
        "full_corpus": args.full_corpus,
        "control": spec,
        "challenger": {
            "model": MODEL,
            "revision": REVISION,
            "dimensions": int(alternate.shape[1]),
        },
        "pool_articles": len(ids),
        "pool_passages": len(paths),
        "passages_above_challenger_context": sum(
            length > model.max_seq_length for length in lengths
        ),
        "challenger_max_length": model.max_seq_length,
        "challenger_cpu_build_ms": index_ms,
    }
    rows = []
    for cohort, cases in cohorts.items():
        for case in cases:
            query, vector, incumbent_latency = (
                incumbent_query(case) if args.full_corpus else queries[case.row_id]
            )
            started = perf_counter()
            alternate_query = model.encode(
                QUERY_PREFIX + query, normalize_embeddings=True, show_progress_bar=False
            )
            alternate_latency = (perf_counter() - started) * 1000
            for name, matrix, query_vector, embedding_ms in (
                ("bge-m3", baseline, normalize(vector), incumbent_latency),
                ("bge-small", alternate, alternate_query, alternate_latency),
            ):
                ranked = ranked_articles(matrix, query_vector, paths)
                gold = set(case.gold_ids)
                rows.append(
                    {
                        "cohort": cohort,
                        "question_id": case.row_id,
                        "encoder": name,
                        "gold_ids": case.gold_ids,
                        "embedding_ms": embedding_ms,
                        **score(ranked, gold),
                        "recall_at_20": len(gold & set(ranked[:20])) / len(gold),
                    }
                )
        print(f"Ranked {len(cases)} {cohort} queries", flush=True)
    if model_spec() != spec:
        raise ValueError("Encoder model changed during evaluation")
    for cohort in cohorts:
        print(cohort, flush=True)
        for name in ("bge-m3", "bge-small"):
            group = [
                row
                for row in rows
                if row["cohort"] == cohort and row["encoder"] == name
            ]
            samples = [row["embedding_ms"] for row in group]
            print(
                name,
                round(np.mean([row["recall_at_5"] for row in group]), 4),
                round(percentile(samples, 0.95), 1),
                flush=True,
            )
    (args.output_dir / "encoder-cases.jsonl").write_text(
        "".join(json.dumps(row, separators=(",", ":")) + "\n" for row in rows),
        encoding="utf-8",
    )
    (args.output_dir / "encoder-snapshot.json").write_text(
        json.dumps(summary, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
