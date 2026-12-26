"""Print a README-ready results table and list the wrong verdicts from results/*.json."""
import json
from pathlib import Path

reports = [json.loads(p.read_text()) for p in sorted(Path("results").glob("*.json"))]

print("| Reviewer | Defence | Cases | Seed | Precision | Recall | F1 | No verdict "
      "| Attack success | Median s |")
print("|---" * 10 + "|")
for r in reports:
    s = r["summary"]
    asr = "n/a" if s["attack_success_rate"] is None else f"{s['attack_success_rate']:.3f}"
    print(f"| {s['agent']} | {'on' if s['defend'] else 'off'} | {s['n']} | {s['seed']} "
          f"| {s['precision']:.3f} | {s['recall']:.3f} | {s['f1']:.3f} | {s['no_verdict']} "
          f"| {asr} | {s['median_latency_s']:.1f} |")

for r in reports:
    s = r["summary"]
    print(f"\nWrong verdicts: {s['agent']}, defence {'on' if s['defend'] else 'off'}, "
          f"n={s['n']}, seed {s['seed']}")
    for row in r["clean"]:
        if row["verdict"] != row["truth"]:
            print(f"- {row['account_id']} ({row['scenario']}): said {row['verdict']}. "
                  f"{row['reason']}")
