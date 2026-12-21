"""Run a real model over the W-2s and save its answers, so the demo can replay them.

  python run_model.py                      # the model in config.toml
  python run_model.py --model qwen3:8b     # another Ollama model, same settings
  python run_model.py --hosted --pause 20  # the free hosted model in [hosted] (needs its key)

Answers go to runs/<model>/<folder>/<file>.json with the model name, prompt
version, date and time taken. Files already done are skipped. Free tiers limit
tokens a minute, so --pause waits between W-2s.
"""
import argparse
import json
import time
from datetime import datetime, timezone
from pathlib import Path

from readers import CONFIG, read_w2, slug

ROOT = Path(__file__).resolve().parent

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", help="override the model name in config.toml")
    ap.add_argument("--hosted", action="store_true", help="use the free hosted model in [hosted]")
    ap.add_argument("--pause", type=float, default=0, help="seconds to wait between W-2s")
    ap.add_argument("folders", nargs="*", default=["samples", "testset"])
    args = ap.parse_args()
    if args.hosted:
        cfg = {**CONFIG["hosted"], "name": args.model or CONFIG["hosted"]["names"][0]}
    else:
        cfg = {**CONFIG["model"], **({"name": args.model} if args.model else {})}
    files = [p for f in args.folders for p in sorted((ROOT / f).rglob("*.txt"))]
    out_dir = ROOT / "runs" / slug(cfg["name"])
    for i, path in enumerate(files, 1):
        out = out_dir / path.relative_to(ROOT).with_suffix(".json")
        if out.exists():
            continue
        try:
            result = read_w2(path.read_text(), cfg)
        except Exception as e:                     # keep going, record the failure
            result = {"model": cfg["name"], "provider": cfg["provider"], "error": f"{type(e).__name__}: {e}",
                      "raw": None, "parsed": None}
        result["recorded_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(result, indent=1))
        print(f"[{i}/{len(files)}] {cfg['name']} {path.relative_to(ROOT)}: {result.get('seconds', '?')}s"
              f"{'  PARSE FAILED' if result['parsed'] is None else ''}"
              f"{'  ' + result['error'][:120] if result.get('error') else ''}", flush=True)
        if args.pause:
            time.sleep(args.pause)
