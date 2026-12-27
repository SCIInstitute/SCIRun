# Review model benchmark

Checks whether a local model's PR reviews are worth having, before anything is built around them ([#2875](https://github.com/SCIInstitute/SCIRun/issues/2875)). It also compares the review brief from [#2968](https://github.com/SCIInstitute/SCIRun/issues/2968) with a free-form one.

Seven merged PRs: five that introduced a bug a later PR fixed, and two controls with no known bug. The script sends each diff to a model through Ollama and saves the review. You score the reviews by hand against [ANSWERS.md](ANSWERS.md).

Needs Python 3.9+, git, a SCIRun clone with full history, and Ollama running. No Python packages.

## Run

```bash
python scripts/review_bench/run.py --dry-run          # prompt sizes only, no model needed
python scripts/review_bench/run.py --model <name>     # both briefs, all seven PRs
python scripts/review_bench/run.py --model <name> --context files --num-ctx 131072 --pr 2761
```

Results go to `review_bench_results/` in the current directory: one Markdown file per review, plus `scores.csv`. Finished reviews are skipped, so an interrupted run picks up where it stopped. A failed or cut-off review is run again.

`--context` sets what the model sees:
- `diff` (default): the diff with 10 lines of context
- `functions`: the diff with whole surrounding functions
- `files`: the diff plus the full text of every changed source file

Ollama silently drops the start of a prompt that doesn't fit, so the script skips a case whose estimated size is over `--num-ctx`, and marks a review `truncated` if the model read much less than was sent.

## Score

Fill in the last columns of `scores.csv`:
- `caught`: 1, 0.5 or 0, from the answer key. Leave it blank for controls.
- `noise`: the number of findings that are wrong or not worth acting on.

## Go or no-go

A suggested bar, to settle before looking at any results. For the best model and brief:
- **Catches at least 2 of the 5 bugs**, and
- **averages at most 2 noise findings** per review, controls included.

Run the winner three times (`--runs 3`) before deciding: one lucky catch isn't a signal. Five bugs is a small sample, so this can rule a model out but only weakly rule one in.

Two limits. The checklist brief was written after the bugs were chosen. Its platform section and the "new branch" line go beyond #2968 and may favor these cases. And the PR descriptions in `cases.json` are shortened from the originals.
