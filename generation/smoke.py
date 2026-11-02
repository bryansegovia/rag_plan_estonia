"""Bounded diagnostic smoke: exactly 18 known cases, one model, one call per case."""
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from retrieval.core import ROOT, digest, load_config, write_json
from .contracts import output_schema
from .provider import GeminiProvider, CredentialsMissing, safe_error
from .service import make_payload, system_prompt, generate_once

SMOKE_IDS = ["direct-05", "direct-08", "paraphrase-10", "figures_units_dates-06",
    "figures_units_dates-09", "verified_table-05", "verified_table-06", "multichunk-09",
    "multichunk-05", "hard_negative-06", "hard_negative-07", "hard_negative-08",
    "hard_negative-10", "partial_compound-08", "partial_compound-10", "outside-01",
    "missing_visual-05", "unpreserved_table-05"]
BASE = ROOT / "data/phase3"


def generation_config():
    return json.loads((ROOT / "config/generation.json").read_text(encoding="utf-8"))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def prepare():
    from retrieval.search import SearchEngine
    from retrieval.store import QdrantStore
    from retrieval.embeddings import LocalEmbedder
    if (BASE / "smoke_manifest.json").exists():
        raise RuntimeError("Smoke inputs are already frozen; refuse overwrite.")
    cfg = load_config()
    gc = generation_config()
    if gc["smoke_count"] != 18 or gc["repetitions"] != 1 or gc["models_per_run"] != 1 or gc["top_k"] != 5:
        raise ValueError("Only the authorized 18 x 1 x 1 smoke is supported.")
    dataset = json.loads((ROOT / "data/phase22/pilot.json").read_text(encoding="utf-8"))
    historical = {q["id"]: q for q in dataset["questions"]}
    snapshots = {r["id"]: r["retrieval"] for r in map(json.loads,
        (ROOT / "data/phase22/retrieved_top5.jsonl").read_text(encoding="utf-8").splitlines())}
    rows = []
    files = {"config/generation.json", "generation/system_prompt.txt"}
    store = QdrantStore(cfg)
    try:
        engine = SearchEngine(cfg, store, LocalEmbedder(cfg))
        if digest(engine.chunks) != dataset["corpus_fingerprint"]:
            raise ValueError("Source corpus differs from historical pilot.")
        for ident in SMOKE_IDS:
            q = historical[ident]
            retrieval = engine.search(q["question"], top_k=5)
            current_ids = [h["chunk"]["id"] for h in retrieval["results"]]
            previous_ids = [h["chunk"]["id"] for h in snapshots[ident]["results"]]
            if current_ids != previous_ids:
                raise ValueError(f"Top5 changed for {ident}; review labels before any generation.")
            payload = make_payload(q["question"], retrieval, engine.chunks)
            if len(payload["chunks"]) != 5:
                raise ValueError("Smoke requires all five full chunks.")
            folder = BASE / "cases" / ident
            write_json(folder / "input.json", payload)
            write_json(folder / "retrieval.json", retrieval)
            write_json(folder / "schema.json", output_schema(current_ids))
            for name in ("input.json", "retrieval.json", "schema.json"):
                files.add(str((folder / name).relative_to(ROOT)).replace("\\", "/"))
            rows.append({"id": ident, "question": q["question"], "category": q["category"],
                "corpus_sufficient": q["corpus_sufficient"], "top5_sufficient": q["top5_sufficient"],
                "reference_parts": q["parts"], "top5_ids": current_ids, "historical_top5_identical": True})
            print("PREPARED", ident, flush=True)
    finally:
        store.client.close()
    write_json(BASE / "smoke_questions.json", {"diagnostic_regression_only": True,
        "not_a_blind_evaluation": True, "questions": rows})
    files.add("data/phase3/smoke_questions.json")
    write_json(BASE / "smoke_manifest.json", {"frozen_before_generation": True,
        "count": 18, "repetitions": 1, "models_per_run": 1,
        "files": {name: sha(ROOT / name) for name in sorted(files)}})


def verify_smoke():
    manifest = json.loads((BASE / "smoke_manifest.json").read_text(encoding="utf-8"))
    for name, expected in manifest["files"].items():
        if sha(ROOT / name) != expected:
            raise ValueError("Frozen smoke input changed: " + name)
    return manifest


def discover():
    provider = None
    try:
        provider = GeminiProvider(generation_config())
        report = provider.discover(BASE / "model_availability.json")
        selected = provider.select()
        print(json.dumps({"status": report["status"], "available_generate_content_models": report["generate_content_models"],
                          "selected": selected}, ensure_ascii=False, indent=2))
    except CredentialsMissing as exc:
        write_json(BASE / "model_availability.json", {"status": "credentials_missing", "generation_calls": 0,
                                                      "error": safe_error(exc)})
        raise
    finally:
        if provider:
            provider.close()


def run(availability_fallback=False):
    verify_smoke()
    cfg = generation_config()
    questions = json.loads((BASE / "smoke_questions.json").read_text(encoding="utf-8"))["questions"]
    if len(questions) != 18 or [q["id"] for q in questions] != SMOKE_IDS:
        raise ValueError("Unauthorized smoke dataset size/order.")
    provider = GeminiProvider(cfg)
    try:
        # Re-query this client's key before every new process that may generate.
        output_base = BASE / "runs/availability-fallback" if availability_fallback else BASE
        provider.discover(output_base / "model_availability.json")
        selected = provider.select()
        if availability_fallback:
            previous = [json.loads(p.read_text(encoding="utf-8")) for p in (BASE / "cases").glob("*/result.json")]
            if len(previous) < 2 or any(r.get("status") != "api_error" or r.get("error", {}).get("code") != 503 for r in previous):
                raise ValueError("Availability fallback is allowed only after at least two 503s and no model output.")
            candidates = [m for m in cfg["preferred_models"] if m in provider.discovered and m != selected]
            if not candidates:
                raise ValueError("No listed fallback model available.")
            selected = candidates[0]
        runtime_path = output_base / "runtime_config.json"
        runtime = {"selected_model": selected, "settings": cfg, "prompt_sha256": sha(ROOT / "generation/system_prompt.txt"),
                   "wire_pages_generated_by_model": False, "pages_derived_by_python": True}
        if runtime_path.exists() and json.loads(runtime_path.read_text(encoding="utf-8")) != runtime:
            raise ValueError("Runtime configuration changed; refuse mixing models/settings in smoke.")
        write_json(runtime_path, runtime)
        if availability_fallback:
            write_json(BASE / "active_run.json", {"output_base": str(output_base.relative_to(ROOT)).replace("\\", "/"),
                "reason": "Primary model returned two 503 high-demand errors without any generated output; unchanged questions, contexts and prompt.",
                "model": selected, "primary_errors_preserved": True})
        for question in questions:
            verify_smoke()
            input_folder = BASE / "cases" / question["id"]
            folder = output_base / "cases" / question["id"]
            folder.mkdir(parents=True, exist_ok=True)
            attempt = folder / "attempt.json"
            if attempt.exists():
                print("SKIP_ALREADY_ATTEMPTED", question["id"], flush=True)
                continue
            payload = json.loads((input_folder / "input.json").read_text(encoding="utf-8"))
            # Reserve before sending; no implicit retry if a process dies after dispatch.
            with attempt.open("x", encoding="utf-8") as file:
                json.dump({"model": selected, "started_at_utc": datetime.now(timezone.utc).isoformat(),
                           "max_http_attempts": 1}, file)
            result = generate_once(provider, selected, payload)
            write_json(folder / "result.json", result)
            if result.get("raw_text") is not None:
                (folder / "raw_text.txt").write_text(result["raw_text"], encoding="utf-8")
            if result.get("raw_response") is not None:
                write_json(folder / "raw_response.json", result["raw_response"])
            if result.get("validation") is not None:
                write_json(folder / "validation.json", result["validation"])
            print("COMPLETED", question["id"], result["status"], flush=True)
            if result["status"] == "api_error":
                # Do not multiply quota/auth/configuration failures or silently switch models.
                print("STOP_ON_API_ERROR; see redacted case result", flush=True)
                break
    finally:
        provider.close()
