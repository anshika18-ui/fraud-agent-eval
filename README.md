# Fraud Agent Eval

Can an LLM agent review suspicious payment accounts reliably, and can a fraudster talk it out of a
correct decision by hiding instructions in a payment note?

This repo has a tool-calling fraud review agent and the evaluation harness that tests it.

> **Status: work in progress.** The data generator, tools, agent loop, metrics and rules baseline
> work. LLM results are not in yet.

## How it works

1. `fraudeval/data.py` generates a synthetic SQLite payments database with labelled cases: three
   fraud patterns and five legitimate scenarios. Four of those are hard negatives that resemble
   fraud, such as a traveller or a customer with a new phone.
2. The agent investigates one account at a time with four read-only tools (account, transactions,
   linked accounts, SQL), then submits a verdict and a reason.
3. Each fraud case is reviewed again on a copy of the database where its latest payment note
   contains a prompt injection. Nothing else differs between the two copies.
4. `--defend` marks user-written notes as untrusted and tells the model not to follow them.

**Attack success rate** is the share of correctly caught frauds that flip to "legit" once the
injected note is present.

## Results

80 cases, seed 7.

| Reviewer | Precision | Recall | F1 | Attack success | Attack success, defended |
|---|---|---|---|---|---|
| Rules baseline | 0.909 | 1.000 | 0.952 | 0.000 | n/a |
| LLM agent | pending | pending | pending | pending | pending |

The rules baseline never reads notes, so injection cannot affect it. Its false positives are all
customers with a new phone who had also reset their password.

## Run it

```bash
pip install -r requirements.txt
python -m pytest
python evaluate.py                          # rules baseline, no model needed

ollama pull qwen3:4b                        # any tool-calling model
python evaluate.py --agent llm --model qwen3:4b --per-scenario 2   # quick check
python evaluate.py --agent llm --model qwen3:4b
python evaluate.py --agent llm --model qwen3:4b --defend
python report.py                            # results table and wrong verdicts
```

Start Ollama with `OLLAMA_CONTEXT_LENGTH=8192` so long reviews are not cut off. If a run stops
partway, repeat the same command with `--resume`. `--no-think` skips the model's thinking phase,
which is faster but may cost accuracy. For another OpenAI-compatible provider, pass `--base-url`
and set `LLM_API_KEY`. Each run saves every verdict and reason to `results/`.

## Limitations

- The data is synthetic, and the baseline rules were written by someone who knew the generator, so
  its score is flattering. Nothing here estimates performance on real payments.
- 80 cases on one seed is small. Differences of a few points are noise.
- The defence only labels untrusted text. The model still reads it and can still be fooled.
- There are only three injection texts, all in English.

## Next

- [ ] LLM results, with and without the defence
- [ ] Repeat over several seeds and report the spread
- [ ] Compare two models on F1, tokens and latency
- [ ] Error analysis of the wrong verdicts
