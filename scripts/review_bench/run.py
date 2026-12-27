#!/usr/bin/env python3
"""Send known-bug PRs to a local model and save its reviews. See README.md."""
import argparse
import csv
import json
import re
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
# C++ diffs run about 3 bytes per token; low on purpose, so the size check errs towards skipping.
BYTES_PER_TOKEN = 3
# ":(top)" because git runs from this directory, not the repo root.
PATHS = [":(top)src", ":(top,exclude)*.srn5", ":(top,exclude)*.ui"]
SOURCE = (".cc", ".cpp", ".h", "CMakeLists.txt", ".module")
COLUMNS = ["file", "model", "brief", "context", "run", "pr", "kind", "status", "prompt_tokens",
           "output_tokens", "tokens_per_s", "seconds", "gpu_percent", "caught", "noise", "notes"]


def git(*args):
    out = subprocess.run(["git", "-C", str(HERE), *args], capture_output=True)
    if out.returncode:
        sys.exit(f"git {args[0]} failed: {out.stderr.decode('utf-8', 'replace').strip()}")
    return out.stdout.decode("utf-8", "replace")


def changes(case, context):
    base, merge = case["merge"] + "^1", case["merge"]
    text = "## Diff\n\n" + git("diff", "-W" if context == "functions" else "-U10", base, merge, "--", *PATHS)
    if context == "files":
        names = git("diff", "--name-only", "--no-relative", "--diff-filter=d", base, merge, "--", *PATHS)
        for name in names.splitlines():
            if name.endswith(SOURCE):
                text += f"\n## Full file after the change: {name}\n\n" + git("show", f"{merge}:{name}")
    return text


def prompt(case, brief, context):
    def read(name):
        return (HERE / "briefs" / f"{name}.md").read_text(encoding="utf-8").strip()
    # Instructions go last too: long diffs push the ones at the top out of focus.
    return "\n\n".join([read(brief), f"# {case['title']}\n\n{case['description']}",
                        changes(case, context), "# Your review\n\n" + read("output_format")])


def call(url, path, body=None):
    request = urllib.request.Request(url.rstrip("/") + path, headers={"Content-Type": "application/json"},
                                     data=None if body is None else json.dumps(body).encode())
    with urllib.request.urlopen(request, timeout=7200) as response:
        return json.load(response)


def gpu_percent(url, model):
    """Share of the loaded model in VRAM; under 100 means it spilled into system RAM."""
    for m in call(url, "/api/ps").get("models", []):
        if model in (m.get("name"), m.get("model"), m.get("name", "").split(":")[0]) and m.get("size"):
            return round(100 * m.get("size_vram", 0) / m["size"])
    return ""


def context_limit(url, model):
    info = call(url, "/api/show", {"model": model}).get("model_info", {})
    return next((v for k, v in info.items() if k.endswith(".context_length")), None)


def review(args, model, text, run):
    reply = call(args.url, "/api/chat", {
        "model": model, "stream": False, "messages": [{"role": "user", "content": text}],
        "options": {"num_ctx": args.num_ctx, "num_predict": args.num_predict,
                    "temperature": args.temperature, "seed": run}})
    seconds = reply.get("eval_duration", 0) / 1e9
    read, wrote = reply.get("prompt_eval_count", 0), reply.get("eval_count", 0)
    answer = reply["message"]["content"].strip()
    status = "ok"
    if read < len(text.encode()) / 5:
        status = "truncated"
    elif reply.get("done_reason") == "length" or not answer:
        status = "cut off"
    return answer, {
        "status": status, "prompt_tokens": read, "output_tokens": wrote,
        "tokens_per_s": round(wrote / seconds, 1) if seconds else "",
        "seconds": round(reply.get("total_duration", 0) / 1e9),
        "gpu_percent": gpu_percent(args.url, model)}


def load_scores(path):
    if not path.exists():
        return {}
    with path.open(newline="", encoding="utf-8") as f:
        return {row["file"]: row for row in csv.DictReader(f)}


def save_scores(path, rows):
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, COLUMNS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows.values())


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model", action="append", default=[], help="Ollama model name; repeat for several")
    p.add_argument("--brief", choices=["checklist", "freeform"], action="append", help="default: both")
    p.add_argument("--context", choices=["diff", "functions", "files"], default="diff")
    p.add_argument("--pr", type=int, action="append", help="only this PR; repeat for several")
    p.add_argument("--runs", type=int, default=1)
    p.add_argument("--num-ctx", type=int, default=65536)
    p.add_argument("--num-predict", type=int, default=8192, help="includes any thinking tokens")
    p.add_argument("--temperature", type=float, default=0.2)
    p.add_argument("--url", default="http://localhost:11434")
    p.add_argument("--out", type=Path, default=Path("review_bench_results"))
    p.add_argument("--dry-run", action="store_true", help="write the prompts and their sizes; call no model")
    args = p.parse_args()
    if not args.model and not args.dry_run:
        p.error("give at least one --model, or --dry-run")

    cases = json.loads((HERE / "cases.json").read_text(encoding="utf-8"))
    unknown = set(args.pr or []) - {c["pr"] for c in cases}
    if unknown:
        p.error(f"not in cases.json: {sorted(unknown)}")
    cases = [c for c in cases if not args.pr or c["pr"] in args.pr]
    args.out.mkdir(parents=True, exist_ok=True)
    scores_path = args.out / "scores.csv"
    rows = load_scores(scores_path)

    prompts = {}
    for case in cases:
        for brief in args.brief or ["checklist", "freeform"]:
            text = prompt(case, brief, args.context)
            size = len(text.encode()) // BYTES_PER_TOKEN
            fits = size + args.num_predict <= args.num_ctx
            print(f"#{case['pr']} {case['kind']:7} {brief:9} {args.context:9} ~{size:6} tokens"
                  + ("" if fits else f"  SKIPPED: needs --num-ctx {size + args.num_predict} or more"))
            if args.dry_run:
                path = args.out / "prompts" / f"pr{case['pr']}-{brief}-{args.context}.md"
                path.parent.mkdir(exist_ok=True)
                path.write_text(text, encoding="utf-8")
            elif fits:
                prompts[case["pr"], brief] = case, text
    if args.dry_run:
        return 0

    failed = 0
    # One model at a time, so Ollama loads each only once.
    for model in args.model:
        try:
            limit = context_limit(args.url, model)
        except urllib.error.HTTPError as e:
            sys.exit(f"{model}: {e.read().decode('utf-8', 'replace')[:200]}")
        except (urllib.error.URLError, TimeoutError) as e:
            sys.exit(f"Can't reach Ollama at {args.url}: {e}")
        if limit and limit < args.num_ctx:
            sys.exit(f"{model} only supports {limit} tokens of context; pass --num-ctx {limit}")
        for run in range(1, args.runs + 1):
            for (pr, brief), (case, text) in prompts.items():
                folder = re.sub(r"[^\w.-]+", "_", model)
                name = f"{folder}/pr{pr}-{brief}-{args.context}-run{run}.md"
                if rows.get(name, {}).get("status") == "ok":
                    continue
                print(f"{name} ... ", end="", flush=True)
                row = {"file": name, "model": model, "brief": brief, "context": args.context,
                       "run": run, "pr": pr, "kind": case["kind"]}
                try:
                    answer, stats = review(args, model, text, run)
                except urllib.error.HTTPError as e:
                    answer, stats = "", {"status": "error", "notes": e.read().decode("utf-8", "replace")[:200]}
                except (urllib.error.URLError, TimeoutError) as e:
                    sys.exit(f"\nCan't reach Ollama at {args.url}: {e}")
                rows[name] = {**row, **stats}
                if answer:
                    path = args.out / name
                    path.parent.mkdir(exist_ok=True)
                    path.write_text(f"<!-- {model}, #{pr}, {brief}, {args.context}, run {run} -->\n\n{answer}\n",
                                    encoding="utf-8")
                save_scores(scores_path, rows)
                failed += stats["status"] != "ok"
                print(f"{stats['status']} {stats.get('seconds', '')}s {stats.get('tokens_per_s', '')} tok/s"
                      f" {stats.get('notes', '')}")
    print(f"\nScore the reviews in {scores_path} against ANSWERS.md.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
