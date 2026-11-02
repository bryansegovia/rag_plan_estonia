"""Run from repository root: python -m retrieval {index,search,evaluate}."""
import argparse
import hashlib
import json
import sys
import time

from .core import ROOT, load_chunks, load_config, write_json
from .embeddings import LocalEmbedder
from .store import QdrantStore
from .indexing import index_chunks
from .search import SearchEngine
from .evaluation import evaluate


def main():
    parser = argparse.ArgumentParser(description="Recuperación local del Plan Estonia, sin generación")
    parser.add_argument("--config", default="config/retrieval.json")
    commands = parser.add_subparsers(dest="command", required=True)
    index = commands.add_parser("index")
    index.add_argument("--report", default="data/phase2/index_report.json")
    query = commands.add_parser("search")
    query.add_argument("question")
    query.add_argument("--top-k", type=int, default=5)
    query.add_argument("--page", type=int)
    query.add_argument("--program", help="Valor exacto del metadato program")
    query.add_argument("--relational", action="store_true", help="Declara una consulta de asociaciones; mantiene el filtro seguro")
    query.add_argument("--json", action="store_true")
    query.add_argument("--output", help="Guardar el resultado completo JSON")
    evaluation = commands.add_parser("evaluate")
    evaluation.add_argument("--dataset", default="data/phase2/evaluation.json")
    evaluation.add_argument("--output", default="data/phase2/evaluation_results.json")
    args = parser.parse_args()
    started = time.perf_counter()
    config = load_config(args.config)
    store, embedder = QdrantStore(config), LocalEmbedder(config)
    if args.command == "index":
        report = index_chunks(load_chunks(ROOT / config["source"]), config, store, embedder)
        report["source_sha256"] = hashlib.sha256((ROOT / config["source"]).read_bytes()).hexdigest()
        report["config"] = config
        write_json(ROOT / args.report, report)
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        engine = SearchEngine(config, store, embedder)
        if args.command == "evaluate":
            result = evaluate(json.loads((ROOT / args.dataset).read_text(encoding="utf-8")), engine)
            write_json(ROOT / args.output, result)
            print(json.dumps({k: v for k, v in result.items() if k != "results"}, ensure_ascii=False, indent=2))
        else:
            result = engine.search(args.question, args.top_k, args.page, args.program, args.relational)
            result["process_seconds_excluding_imports"] = time.perf_counter() - started
            result["model_load_seconds"] = embedder.load_seconds
            if args.output:
                write_json(ROOT / args.output, result)
            if args.json:
                print(json.dumps(result, ensure_ascii=False, indent=2))
            else:
                print(result["coverage"]["notice"])
                print(f"Filtro seguro: {result['coverage']['excluded_relational_chunks']} chunks excluidos por limitación relacional.")
                for hit in result["results"]:
                    c = hit["chunk"]
                    print(f"\n{hit['rank']}. {c['id']} | similitud {hit['score']:.6f} | páginas {c['pages']}")
                    print(f"Sección: {c['section']} | Programa: {c['program']}")
                    print(c["text"])
                    if c["warnings"] or c["coverage_limitations"]:
                        print("Advertencias:", json.dumps(c["warnings"], ensure_ascii=False))
                        print("Cobertura:", json.dumps(c["coverage_limitations"], ensure_ascii=False))
                print(f"\nLatencia: {result['timing']['total_seconds']:.3f}s; carga modelo: {embedder.load_seconds:.3f}s")


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    main()
