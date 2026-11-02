"""Offline diagnostic reporting. Never invokes a model or changes the prompt."""
import json
import math
import statistics
from collections import Counter

from retrieval.core import ROOT, write_json
from .contracts import parse_wire
from .smoke import BASE, verify_smoke
from .retry_quota import effective_folder


def confusion(rows, decision_key):
    assessed = [r for r in rows if type(r.get(decision_key)) is bool]
    tp = sum(r[decision_key] and r["top5_sufficient"] for r in assessed)
    fp = sum(r[decision_key] and not r["top5_sufficient"] for r in assessed)
    fn = sum(not r[decision_key] and r["top5_sufficient"] for r in assessed)
    tn = sum(not r[decision_key] and not r["top5_sufficient"] for r in assessed)
    return {"assessed": len(assessed), "unassessed": len(rows) - len(assessed),
        "true_accept": tp, "false_accept": fp, "false_reject": fn, "true_reject": tn,
        "acceptance_precision": tp / (tp + fp) if tp + fp else None,
        "acceptance_recall": tp / (tp + fn) if tp + fn else None,
        "coverage_assessed": (tp + fp) / len(assessed) if assessed else None,
        "accepted_fraction_all_requested": (tp + fp) / len(rows),
        "matrix": {"B_true": {"answer": tp, "abstain": fn}, "B_false": {"answer": fp, "abstain": tn}},
        "false_accept_ids": [r["id"] for r in assessed if r[decision_key] and not r["top5_sufficient"]],
        "false_reject_ids": [r["id"] for r in assessed if not r[decision_key] and r["top5_sufficient"]]}


def make_report():
    verify_smoke()
    questions = json.loads((BASE / "smoke_questions.json").read_text(encoding="utf-8"))["questions"]
    active = BASE / "active_run.json"
    output_base = ROOT / json.loads(active.read_text(encoding="utf-8"))["output_base"] if active.exists() else BASE
    reviews_path = BASE / "semantic_review.json"
    reviews = json.loads(reviews_path.read_text(encoding="utf-8")) if reviews_path.exists() else {"cases": {}}
    rows = []
    for q in questions:
        folder = effective_folder(output_base / "cases" / q["id"])
        result_path = folder / "result.json"
        result = json.loads(result_path.read_text(encoding="utf-8")) if result_path.exists() else {"status": "not_executed"}
        raw_decision = None
        if result.get("raw_text"):
            try:
                wire = parse_wire(result["raw_text"])
                if type(wire) is dict and type(wire.get("answerable")) is bool:
                    raw_decision = wire["answerable"]
            except ValueError:
                pass
        validation = result.get("validation", {})
        output = validation.get("output")
        retrieval = json.loads((BASE / "cases" / q["id"] / "retrieval.json").read_text(encoding="utf-8"))
        rows.append({"id": q["id"], "question": q["question"], "category": q["category"],
            "corpus_sufficient": q["corpus_sufficient"], "top5_sufficient": q["top5_sufficient"],
            "top5_ids": q["top5_ids"], "status": result["status"],
            "raw_answerable": raw_decision, "validated_answerable": output["answerable"] if output else None,
            "validation_errors": validation.get("errors", []), "seconds": result.get("seconds"),
            "usage": result.get("usage"), "error": result.get("error"), "retrieval_timing": retrieval["timing"],
            "semantic_review": reviews["cases"].get(q["id"]), "output": output})
    completed_timings = [r["seconds"] for r in rows if r["raw_answerable"] is not None]
    retrieval_timings = [r["retrieval_timing"]["total_seconds"] for r in rows]
    usage_fields = ("prompt_token_count", "candidates_token_count", "thoughts_token_count", "total_token_count", "cached_content_token_count")
    attempts = []
    for path in sorted(BASE.rglob("result.json")):
        result = json.loads(path.read_text(encoding="utf-8"))
        attempts.append({"path": str(path.relative_to(ROOT)).replace("\\", "/"),
            "status": result["status"], "seconds": result.get("seconds"), "error": result.get("error"),
            "usage_available": bool(result.get("usage"))})
    all_timings = [a["seconds"] for a in attempts if a["seconds"] is not None]
    metrics = {"diagnostic_known_regression_not_blind": True, "questions": len(rows),
        "raw_decisions": confusion(rows, "raw_answerable"), "validated_decisions": confusion(rows, "validated_answerable"),
        "statuses": dict(Counter(r["status"] for r in rows)),
        "latency_scope": "API wall time only; excludes retrieval, discovery and quota waiting. All physical attempts include primary 503s and the preserved 429; one explicit 429 recovery, no successful output repeated.",
        "physical_attempt_count": len(attempts), "attempts": attempts,
        "api_latency_seconds": {"mean_all_attempts": statistics.mean(all_timings) if all_timings else None,
            "p95_all_attempts": sorted(all_timings)[math.ceil(.95 * len(all_timings)) - 1] if all_timings else None,
            "mean_completed": statistics.mean(completed_timings) if completed_timings else None,
            "p95_completed": sorted(completed_timings)[math.ceil(.95 * len(completed_timings)) - 1] if completed_timings else None},
        "retrieval_latency_seconds": {"mean": statistics.mean(retrieval_timings),
            "p95": sorted(retrieval_timings)[math.ceil(.95 * len(retrieval_timings)) - 1],
            "scope": "Actual CPU BGE-M3 + Qdrant during preparation, separate from later API calls; no end-to-end live latency inferred."},
        "reported_usage_totals": {field: sum((r["usage"] or {}).get(field, 0) or 0 for r in rows) for field in usage_fields},
        "attempts_without_usage": [a["path"] for a in attempts if not a["usage_available"]],
        "usage_note": "Totals sum fields actually reported by the SDK. Missing fields are not evidence of zero actual usage; errors have unknown consumption. No cost inferred.",
        "semantic_findings": {"incorrect_answer_ids": [r["id"] for r in rows if r["semantic_review"] and r["semantic_review"].get("answer_correct") is False],
            "unsupported_claim_ids": [r["id"] for r in rows if r["semantic_review"] and r["semantic_review"].get("all_claims_supported") is False],
            "incomplete_citation_context_ids": [r["id"] for r in rows if r["semantic_review"] and r["semantic_review"].get("citation_context_complete") is False]},
        "cost_usd": None, "cost_note": "SDK token usage is not an invoice; account billing tier not inferred from models.list. No billing enabled by this code.",
        "by_category": {cat: confusion([r for r in rows if r["category"] == cat], "validated_answerable") for cat in sorted({r["category"] for r in rows})},
        "semantic_review_complete": all(r["id"] in reviews["cases"] for r in rows if r["raw_answerable"] is not None),
        "cases": rows}
    write_json(BASE / "smoke_metrics.json", metrics)
    text = ["# Fase 3 — Smoke test diagnóstico", "", "No es evaluación independiente ni habilita generación pública.", "",
        "## Configuración", "", "```json", (output_base / "runtime_config.json").read_text(encoding="utf-8").strip(), "```", "",
        "## Prompt exacto", "", "```text", (ROOT / "generation/system_prompt.txt").read_text(encoding="utf-8").strip(), "```", "",
        "## Métricas", "", "```json", json.dumps({k: v for k, v in metrics.items() if k not in ("cases", "by_category")}, ensure_ascii=False, indent=2), "```", "",
        "## Preguntas, contextos completos y resultados", ""]
    for row in rows:
        folder = BASE / "cases" / row["id"]
        payload = json.loads((folder / "input.json").read_text(encoding="utf-8"))
        text += [f"### {row['id']}", "", row["question"], "",
            f"A={row['corpus_sufficient']}; B={row['top5_sufficient']}; estado={row['status']}.", "",
            "Top-5 entregados (texto íntegro, metadatos y orden):", "", "```json", json.dumps(payload, ensure_ascii=False, indent=2), "```", ""]
        raw = effective_folder(output_base / "cases" / row["id"]) / "raw_text.txt"
        text += ["JSON bruto del modelo:", "", "```json", raw.read_text(encoding="utf-8") if raw.exists() else "No hubo JSON del modelo.", "```", "",
            "Resultado de validación y revisión:", "", "```json", json.dumps({"validation_errors": row["validation_errors"], "output": row["output"],
                "semantic_review": row["semantic_review"], "error": row["error"], "api_seconds": row["seconds"], "usage": row["usage"]}, ensure_ascii=False, indent=2), "```", ""]
    (BASE / "smoke_report.md").write_text("\n".join(text), encoding="utf-8")
    print(json.dumps({k: metrics[k] for k in ("statuses", "raw_decisions", "validated_decisions", "api_latency_seconds", "reported_usage_totals")}, indent=2))


if __name__ == "__main__":
    make_report()
