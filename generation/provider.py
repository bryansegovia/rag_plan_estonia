"""Gemini adapter with explicit model discovery and no secret logging."""
import json
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path

from retrieval.core import ROOT, write_json


class CredentialsMissing(RuntimeError):
    pass


def credentials():
    names = ("GEMINI_API_KEY", "GOOGLE_API_KEY")
    for name in names:
        if os.environ.get(name, "").strip():
            return os.environ[name].strip(), "process:" + name
    # Read only the two authorized variable names; do not enumerate credentials.
    if os.name == "nt":
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
                for name in names:
                    try:
                        value, _ = winreg.QueryValueEx(key, name)
                        if isinstance(value, str) and value.strip():
                            return value.strip(), "windows_user:" + name
                    except FileNotFoundError:
                        pass
        except FileNotFoundError:
            pass
    path = ROOT / ".env"
    if path.exists():
        values = {}
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if line.startswith("export "):
                line = line[7:]
            name, sep, value = line.partition("=")
            if sep and name.strip() in names:
                value = value.strip()
                if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                    value = value[1:-1]
                else:
                    value = value.split(" #", 1)[0].strip()
                values[name.strip()] = value
        for name in names:
            if values.get(name):
                return values[name], ".env:" + name
    raise CredentialsMissing("Configure GEMINI_API_KEY locally; never paste the key in logs or chat.")


def safe_error(exc, secret=""):
    message = str(exc)
    if secret:
        message = message.replace(secret, "[REDACTED]")
    message = re.sub(r"AIza[\w-]+", "[REDACTED]", message)
    message = re.sub(r"(?i)([?&]key=)[^&\s]+", r"\1[REDACTED]", message)
    return {"type": type(exc).__name__, "code": getattr(exc, "code", None), "message": message[:2500]}


class GeminiProvider:
    def __init__(self, config):
        from google import genai
        from google.genai import types
        self.config = config
        self._key, self.credential_source = credentials()
        self.client = genai.Client(api_key=self._key, vertexai=False,
            http_options=types.HttpOptions(api_version=config["api_version"],
                timeout=config["timeout_ms"],
                retry_options=types.HttpRetryOptions(attempts=config["http_attempts"])))
        self.discovered = set()

    def close(self):
        self.client.close()

    def discover(self, path):
        start = time.perf_counter()
        report = {"queried_at_utc": datetime.now(timezone.utc).isoformat(),
                  "credential_source": self.credential_source, "api_version": self.config["api_version"],
                  "method": "google.genai.Client.models.list (all pages)",
                  "generation_calls": 0, "models": []}
        try:
            for model in self.client.models.list(config={"page_size": 100}):
                report["models"].append(model.model_dump(mode="json", exclude_none=True))
            self.discovered = {m["name"].removeprefix("models/") for m in report["models"]
                               if "generateContent" in m.get("supported_actions", [])}
            report.update(status="ok", generate_content_models=sorted(self.discovered))
        except Exception as exc:
            report.update(status="api_error", error=safe_error(exc, self._key))
        report["seconds"] = time.perf_counter() - start
        write_json(path, report)
        if report["status"] != "ok":
            raise RuntimeError("Gemini model discovery failed; see redacted inventory.")
        return report

    def select(self):
        for name in self.config["preferred_models"]:
            if name in self.discovered:
                return name
        raise RuntimeError("No configured text model was listed as supporting generateContent; no generation attempted.")

    def generation_config(self, model, system_prompt, schema):
        from google.genai import types
        if model.startswith("gemini-3"):
            thinking = types.ThinkingConfig(thinking_level=self.config["thinking_level_gemini3"])
        else:
            thinking = types.ThinkingConfig(thinking_budget=self.config["thinking_budget_gemini25"])
        return types.GenerateContentConfig(system_instruction=system_prompt,
            temperature=self.config["temperature"], max_output_tokens=self.config["max_output_tokens"],
            response_mime_type="application/json", response_json_schema=schema,
            thinking_config=thinking, tools=[],
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True))

    def generate(self, model, payload, system_prompt, schema):
        from google.genai import types
        if model not in self.discovered:
            raise RuntimeError("Generation prohibited before successful model discovery for this client.")
        # User data is a serialized JSON part, never interpolated into system instructions.
        content = types.Content(role="user", parts=[types.Part.from_text(
            text=json.dumps(payload, ensure_ascii=False, separators=(",", ":")))])
        start = time.perf_counter()
        try:
            response = self.client.models.generate_content(model=model, contents=[content],
                config=self.generation_config(model, system_prompt, schema))
            raw = response.model_dump(mode="json", exclude_none=True)
            candidates = response.candidates or []
            finish = str(candidates[0].finish_reason.value) if candidates and candidates[0].finish_reason else None
            text = response.text or ""
            return {"status": "ok", "seconds": time.perf_counter() - start,
                    "raw_text": text, "raw_response": raw,
                    "finish_reason": finish,
                    "usage": response.usage_metadata.model_dump(mode="json", exclude_none=True) if response.usage_metadata else {}}
        except Exception as exc:
            return {"status": "api_error", "seconds": time.perf_counter() - start,
                    "error": safe_error(exc, self._key), "raw_text": None, "raw_response": None, "usage": None}
