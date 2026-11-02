"""Dense-only local BGE-M3; no generation, API calls or silent truncation."""
import time

from .core import ROOT


class LocalEmbedder:
    def __init__(self, config):
        self.config = config
        self.model = None
        self.load_seconds = 0.0
        self.max_observed_tokens = 0

    def load(self):
        if self.model is not None:
            return
        started = time.perf_counter()
        import torch
        from sentence_transformers import SentenceTransformer
        from huggingface_hub import snapshot_download
        torch.set_num_threads(self.config["threads"])
        snapshot = ROOT / self.config["cache_folder"] / ("models--" + self.config["model"].replace("/", "--")) / "snapshots" / self.config["revision"]
        if not (snapshot / "pytorch_model.bin").exists():
            snapshot = snapshot_download(self.config["model"], revision=self.config["revision"],
                cache_dir=str(ROOT / self.config["cache_folder"]),
                allow_patterns=["config.json", "config_sentence_transformers.json", "modules.json",
                    "sentence_bert_config.json", "sentencepiece.bpe.model", "special_tokens_map.json",
                    "tokenizer.json", "tokenizer_config.json", "pytorch_model.bin", "1_Pooling/config.json"])
        self.model = SentenceTransformer(str(snapshot), device=self.config["device"],
            trust_remote_code=False, local_files_only=True)
        self.model.max_seq_length = self.config["max_sequence_length"]
        if self.model.get_sentence_embedding_dimension() != self.config["dimension"]:
            raise ValueError("Dimensión del modelo incompatible.")
        self.load_seconds = time.perf_counter() - started

    def encode(self, texts):
        self.load()
        lengths = [len(x) for x in self.model.tokenizer(texts, truncation=False)["input_ids"]]
        self.max_observed_tokens = max([self.max_observed_tokens] + lengths)
        if any(n > self.config["max_sequence_length"] for n in lengths):
            raise ValueError("Texto supera la ventana del modelo: se rechaza en vez de truncarlo.")
        return self.model.encode(texts, batch_size=self.config["batch_size"],
            normalize_embeddings=True, show_progress_bar=False, convert_to_numpy=True).tolist()
