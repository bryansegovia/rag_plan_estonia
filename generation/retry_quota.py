"""One explicit recovery of the recorded 429, never a quality-driven repetition."""
import json
from datetime import datetime, timezone

from retrieval.core import ROOT, write_json
from .provider import GeminiProvider
from .service import generate_once
from .smoke import BASE, generation_config, sha, verify_smoke


def effective_folder(folder):
    retry = folder / "retry1"
    return retry if (retry / "result.json").exists() else folder


def run():
    verify_smoke()
    active = json.loads((BASE / "active_run.json").read_text(encoding="utf-8"))
    output_base = ROOT / active["output_base"]
    ident = "missing_visual-05"
    folder = output_base / "cases" / ident
    original = json.loads((folder / "result.json").read_text(encoding="utf-8"))
    if original["status"] != "api_error" or original["error"]["code"] != 429 or original.get("raw_text"):
        raise ValueError("Recovery requires the preserved 429 with no model output.")
    runtime = json.loads((output_base / "runtime_config.json").read_text(encoding="utf-8"))
    cfg = generation_config()
    if runtime["settings"] != cfg or runtime["prompt_sha256"] != sha(ROOT / "generation/system_prompt.txt"):
        raise ValueError("Prompt/settings changed; recovery prohibited.")
    retry = folder / "retry1"
    retry.mkdir(exist_ok=True)
    if (retry / "attempt.json").exists():
        raise ValueError("The single quota recovery was already reserved; no further calls allowed.")
    write_json(retry / "execution_manifest.json", {"reason": "One transport recovery after the recorded quota retry delay; no previous answer existed.",
        "original_error_preserved": True, "prompt_unchanged": True,
        "files": {str(p.relative_to(ROOT)).replace("\\", "/"): sha(p)
                  for p in sorted((ROOT / "generation").glob("*.py"))}})
    provider = GeminiProvider(cfg)
    try:
        provider.discover(retry / "model_availability.json")
        model = runtime["selected_model"]
        if model not in provider.discovered:
            raise ValueError("Original model no longer listed; no alternative selected.")
        payload = json.loads((BASE / "cases" / ident / "input.json").read_text(encoding="utf-8"))
        with (retry / "attempt.json").open("x", encoding="utf-8") as file:
            json.dump({"model": model, "started_at_utc": datetime.now(timezone.utc).isoformat(),
                       "max_http_attempts": 1, "retry_of": "../attempt.json"}, file)
        result = generate_once(provider, model, payload)
        write_json(retry / "result.json", result)
        for key, name in (("raw_response", "raw_response.json"), ("validation", "validation.json")):
            if result.get(key) is not None:
                write_json(retry / name, result[key])
        if result.get("raw_text") is not None:
            (retry / "raw_text.txt").write_text(result["raw_text"], encoding="utf-8")
        print("QUOTA_RECOVERY", ident, result["status"])
    finally:
        provider.close()


if __name__ == "__main__":
    run()
