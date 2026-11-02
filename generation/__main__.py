import argparse
import json
import sys

from retrieval.core import ROOT, load_config, write_json
from .provider import GeminiProvider, safe_error
from .service import make_payload, generate_once
from .smoke import prepare, discover, run, generation_config


def main():
    parser = argparse.ArgumentParser(description="Experimental grounded generation; smoke only, no full benchmark")
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("models", "prepare"):
        commands.add_parser(name)
    smoke = commands.add_parser("smoke")
    smoke.add_argument("--availability-fallback", action="store_true", help="Only after two primary 503s and no generated outputs; same frozen smoke")
    query = commands.add_parser("query", help="One explicit interactive query; not part of smoke")
    query.add_argument("question")
    query.add_argument("--output")
    args = parser.parse_args()
    try:
        if args.command == "models":
            discover()
        elif args.command == "prepare":
            prepare()
        elif args.command == "smoke":
            run(args.availability_fallback)
        else:
            from retrieval.search import SearchEngine
            from retrieval.store import QdrantStore
            from retrieval.embeddings import LocalEmbedder
            provider = GeminiProvider(generation_config())
            store = QdrantStore(load_config())
            try:
                provider.discover(ROOT / "tmp/phase3/query_model_inventory.json")
                model = provider.select()
                base = SearchEngine(load_config(), store, LocalEmbedder(load_config()))
                context = base.search(args.question, top_k=5)
                payload = make_payload(args.question, context, base.chunks)
                result = {"model": model, "input": payload, **generate_once(provider, model, payload)}
                if args.output:
                    write_json(ROOT / args.output, result)
                print(json.dumps(result, ensure_ascii=False, indent=2))
            finally:
                store.client.close()
                provider.close()
    except Exception as exc:
        # Do not dump SDK/client representations or HTTP requests with credentials.
        print(json.dumps({"status": "error", "error": safe_error(exc)}, ensure_ascii=False))
        return 2
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
