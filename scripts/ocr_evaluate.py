"""Selective local OCR experiment. Outputs candidates only; never changes ingestion.

Use the isolated environment documented in data/ocr_evaluation.md.
"""
import argparse
import hashlib
from importlib.metadata import version
import json
import os
from pathlib import Path
import threading
import time
import traceback

REGIONS = {
    "p007": (7, [85.05, 298.58, 510.30, 516.83]),
    "p009-a": (9, [85.05, 113.05, 571.60, 386.79]),
    "p009-b": (9, [85.05, 414.94, 593.75, 641.43]),
    "p010": (10, [85.05, 122.17, 565.65, 343.40]),
}


def table_cell_experiment(doc, output, tessdata):
    """Test a manually inspected grid; recognition does not discover these cells."""
    import psutil
    import pymupdf
    xs = [100, 272.5, 329.5, 386.1, 442.7, 499.3, 556.4]
    ys = [205.1, 242.3, 267.4, 292.6, 317.9, 343.4]
    started = time.perf_counter()
    rows = []
    for top, bottom in zip(ys, ys[1:]):
        row = []
        for left, right in zip(xs, xs[1:]):
            box = [left+.5, top+.5, right-.5, bottom-.5]
            pix = doc[9].get_pixmap(clip=pymupdf.Rect(box), dpi=300, alpha=False)
            with pymupdf.open(stream=pix.pdfocr_tobytes(language="spa+eng", tessdata=str(tessdata.resolve())),
                              filetype="pdf") as ocr:
                row.append({"bbox": box, "text": ocr[0].get_text().strip()})
        rows.append(row)
    result = {"origin": "ocr_candidate", "page": 10, "verified_for_ingestion": False,
              "document_sha256": hashlib.sha256(Path(doc.name).read_bytes()).hexdigest(),
              "method": "Tesseract via PyMuPDF on 30 manually verified cell crops; no automatic table detection",
              "x": xs, "y": ys, "rows": rows, "duration_seconds": time.perf_counter()-started,
              "process_rss_mb": psutil.Process().memory_info().rss/1024**2}
    (output/"p010-tesseract-cells.json").write_text(json.dumps(result, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine", choices=["tesseract", "paddle"], required=True)
    parser.add_argument("--pdf", type=Path, default=Path("documents/PlanEstonia.pdf"))
    parser.add_argument("--output", type=Path, default=Path("data/ocr"))
    parser.add_argument("--tessdata", type=Path, default=Path("tmp/tessdata"))
    parser.add_argument("--cell-experiment", action="store_true")
    args = parser.parse_args()
    import psutil
    import pymupdf
    args.output.mkdir(parents=True, exist_ok=True)
    proc = psutil.Process()
    peak = [proc.memory_info().rss]
    stop = threading.Event()

    def sample():
        while not stop.wait(.1):
            try:
                peak[0] = max(peak[0], proc.memory_info().rss)
            except psutil.Error:
                return

    thread = threading.Thread(target=sample, daemon=True)
    thread.start()
    started = time.perf_counter()
    summary = {"engine": args.engine, "document_sha256": hashlib.sha256(args.pdf.read_bytes()).hexdigest(),
               "regions": [], "ocr_in_definitive_corpus": False,
               "resources_scope": "RSS sampled every 100ms in this process, excluding other processes; CPU process user+system",
               "versions": {p: version(p) for p in ["pymupdf", "psutil"]}}
    try:
        model = None
        if args.engine == "paddle":
            os.environ["PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK"] = "True"
            from paddleocr import PPStructureV3
            summary["versions"].update({p: version(p) for p in ["paddlepaddle", "paddleocr", "paddlex"]})
            model = PPStructureV3(device="cpu", cpu_threads=2, enable_mkldnn=False,
                                  lang="es", use_doc_orientation_classify=False,
                                  use_doc_unwarping=False, use_textline_orientation=False,
                                  use_table_recognition=True, use_seal_recognition=False,
                                  use_formula_recognition=False, use_chart_recognition=False,
                                  use_region_detection=False)
        summary["initialization_seconds"] = time.perf_counter()-started
        with pymupdf.open(args.pdf) as doc:
            for name, (number, bbox) in REGIONS.items():
                begin = time.perf_counter()
                cpu = proc.cpu_times()
                pix = doc[number-1].get_pixmap(clip=pymupdf.Rect(bbox), dpi=300, alpha=False)
                png = args.output / (name+".png")
                pix.save(png)
                candidate = {"page": number, "bbox": bbox, "dpi": 300, "origin": "ocr_candidate",
                             "document_sha256": summary["document_sha256"], "engine": args.engine,
                             "image_sha256": hashlib.sha256(png.read_bytes()).hexdigest(),
                             "verified_for_ingestion": False}
                if model is None:
                    binary = pix.pdfocr_tobytes(language="spa+eng", tessdata=str(args.tessdata.resolve()))
                    with pymupdf.open(stream=binary, filetype="pdf") as ocr:
                        candidate["text"] = ocr[0].get_text()
                        candidate["words"] = [dict(text=w[4], bbox=[bbox[0]+w[0]*72/300, bbox[1]+w[1]*72/300,
                                                                   bbox[0]+w[2]*72/300, bbox[1]+w[3]*72/300])
                                              for w in ocr[0].get_text("words")]
                    candidate["confidence"] = None
                else:
                    results = list(model.predict(str(png), use_table_orientation_classify=False))
                    texts = []
                    ocr_lines = []
                    for i, result in enumerate(results):
                        result.save_to_json(str(args.output / f"{name}-paddle-{i}.json"))
                        result.save_to_markdown(str(args.output / f"{name}-paddle-{i}.md"))
                        # Keep the complete native result as evidence, no inferred series.
                        payload = result.json.get("res", result.json)
                        for block in payload.get("parsing_res_list", []):
                            texts.append(block.get("block_content", ""))
                        raw = payload.get("overall_ocr_res", {})
                        for text, score, polygon in zip(raw.get("rec_texts", []), raw.get("rec_scores", []),
                                                        raw.get("rec_polys", [])):
                            ocr_lines.append({"text": text, "score": score, "pixel_polygon": polygon})
                    candidate["text"] = "\n".join(texts)
                    candidate["ocr_lines"] = ocr_lines
                candidate["duration_seconds"] = time.perf_counter()-begin
                now = proc.cpu_times()
                candidate["cpu_seconds"] = now.user+now.system-cpu.user-cpu.system
                candidate["peak_process_rss_mb"] = peak[0]/1024**2
                (args.output / f"{name}-{args.engine}.json").write_text(
                    json.dumps(candidate, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
                summary["regions"].append({k: candidate[k] for k in
                                          ["page", "bbox", "duration_seconds", "cpu_seconds", "peak_process_rss_mb"]})
                print(name, candidate["duration_seconds"], flush=True)
            if args.cell_experiment and model is None:
                table_cell_experiment(doc, args.output, args.tessdata)
        summary["status"] = "completed"
    except Exception:
        summary["status"] = "failed"
        summary["error"] = traceback.format_exc()
        print(summary["error"], flush=True)
    finally:
        stop.set()
        thread.join()
        summary["total_seconds"] = time.perf_counter()-started
        summary["peak_process_rss_mb"] = peak[0]/1024**2
        (args.output / f"{args.engine}_summary.json").write_text(
            json.dumps(summary, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    if summary["status"] != "completed":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
