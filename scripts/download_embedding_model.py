"""Download the pinned public model, checking the weight digest before use.

Small files use huggingface_hub. A fresh resolve URL avoids stale CDN redirects
observed on this Windows host. Downloads are local artifacts, never remote
inference. No document content is sent to Hugging Face.
"""
import hashlib
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from retrieval.core import ROOT, load_config, write_json

WEIGHT_SHA256 = "b5e0ce3470abf5ef3831aa1bd5553b486803e83251590ab7ff35a117cf6aad38"


def main():
    import requests
    from huggingface_hub import snapshot_download
    config = load_config()
    if (config["model"], config["revision"]) != ("BAAI/bge-m3", "5617a9f61b028005a4858fdac845db406aefb181"):
        raise ValueError("Este descargador verifica únicamente la revisión BGE-M3 aprobada.")
    start = time.perf_counter()
    folder = Path(snapshot_download(config["model"],revision=config["revision"],
        cache_dir=str(ROOT/config["cache_folder"]),allow_patterns=["config.json",
        "config_sentence_transformers.json", "modules.json", "sentence_bert_config.json",
        "sentencepiece.bpe.model", "special_tokens_map.json", "tokenizer.json",
        "tokenizer_config.json", "1_Pooling/config.json"]))
    target = folder/"pytorch_model.bin"
    if not target.exists():
        url = f"https://huggingface.co/{config['model']}/resolve/{config['revision']}/pytorch_model.bin?download=true&nocache={time.time_ns()}"
        with requests.get(url,stream=True,timeout=(30,60)) as response:
            response.raise_for_status()
            temp = target.with_suffix(".partial")
            sha, size, last = hashlib.sha256(), 0, time.perf_counter()
            with temp.open("wb") as stream:
                for block in response.iter_content(1024*1024):
                    stream.write(block)
                    sha.update(block)
                    size += len(block)
                    if time.perf_counter()-last > 10:
                        print(f"{size:,} bytes",flush=True)
                        last = time.perf_counter()
            if sha.hexdigest() != WEIGHT_SHA256:
                raise ValueError("SHA-256 del modelo incorrecto: no se activará el archivo descargado.")
            temp.replace(target)
    with target.open("rb") as stream:
        sha = hashlib.file_digest(stream, "sha256").hexdigest()
    if sha != WEIGHT_SHA256:
        raise ValueError("SHA-256 del modelo local incorrecto.")
    write_json(ROOT/"data/phase2/model_manifest.json",{"model":config["model"],"revision":config["revision"],
        "weight_sha256":sha,"weight_bytes":target.stat().st_size,
        "verification_seconds":time.perf_counter()-start,
        "files":[{"name":str(p.relative_to(folder)),"bytes":p.stat().st_size,
                  "sha256":hashlib.sha256(p.read_bytes()).hexdigest()}
                 for p in sorted(folder.rglob("*")) if p.is_file() and p.suffix in (".json", ".model") and "onnx" not in p.parts]})
    print(f"Modelo verificado: {sha}")


if __name__ == "__main__":
    main()
