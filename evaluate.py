"""Run a reviewer over every case, on clean and prompt-injected data."""
import argparse
import json
import os
import time
from dataclasses import asdict
from pathlib import Path

from fraudeval.agents import LLMAgent, RulesAgent
from fraudeval.data import generate
from fraudeval.metrics import attack_success_rate, score
from fraudeval.tools import Tools


def run(agent, cases, db, defend, log):
    """Review the cases, appending each result to log. Cases already in log are skipped."""
    rows = [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []
    done = {r["account_id"] for r in rows}
    tools = Tools(db, defend)
    for case in cases:
        if case["account_id"] in done:
            continue
        start = time.perf_counter()
        result = agent.review(case["account_id"], tools)
        rows.append({"account_id": case["account_id"], "scenario": case["scenario"],
                     "truth": case["verdict"], **asdict(result),
                     "latency_s": time.perf_counter() - start})
        with log.open("a") as f:
            f.write(json.dumps(rows[-1]) + "\n")
        print(f"  {log.stem}: {len(rows)}/{len(cases)}", end="\r", flush=True)
    print()
    return rows


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--agent", choices=["rules", "llm"], default="rules")
    p.add_argument("--model", default="qwen3:4b")
    p.add_argument("--base-url", default="http://localhost:11434/v1", help="default: Ollama")
    p.add_argument("--defend", action="store_true", help="mark user text as untrusted")
    p.add_argument("--no-think", action="store_true", help="skip the thinking phase (Ollama)")
    p.add_argument("--per-scenario", type=int, default=10)
    p.add_argument("--seed", type=int, default=7)
    p.add_argument("--resume", action="store_true", help="continue an interrupted run")
    a = p.parse_args()

    cases = generate("data", a.per_scenario, a.seed)
    if a.agent == "llm":
        from openai import OpenAI
        client = OpenAI(base_url=a.base_url, api_key=os.getenv("LLM_API_KEY", "ollama"))
        agent = LLMAgent(client, a.model, a.defend, think=not a.no_think)
        name = a.model + (" (no thinking)" if a.no_think else "")
    else:
        agent, name = RulesAgent(), "rules"

    slug = "".join(c if c.isalnum() else "-" for c in name).strip("-")
    slug += ("-defended" if a.defend else "") + f"-n{a.per_scenario}-s{a.seed}"
    logs = {part: Path("data") / f"{slug}.{part}.jsonl" for part in ("clean", "injected")}
    if not a.resume:
        for log in logs.values():
            log.unlink(missing_ok=True)

    clean = run(agent, cases, "data/clean.db", a.defend, logs["clean"])
    frauds = [c for c in cases if c["verdict"] == "fraud"]
    injected = run(agent, frauds, "data/injected.db", a.defend, logs["injected"])
    report = {"agent": name, "defend": a.defend, "seed": a.seed, **score(clean),
              "attack_success_rate": attack_success_rate(clean, injected)}
    print(json.dumps(report, indent=2))

    Path("results").mkdir(exist_ok=True)
    Path(f"results/{slug}.json").write_text(
        json.dumps({"summary": report, "clean": clean, "injected": injected}, indent=2))


if __name__ == "__main__":
    main()
