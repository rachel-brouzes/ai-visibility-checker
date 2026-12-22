# AI Visibility Checker

Asks AI assistants the questions your future clients ask, then measures how often
your business gets named or cited. Built by Rachel Brouzes (Fourth House Development).

It is a small evaluation harness: a fixed test set of questions, a detector that
is itself tested, repeated runs to deal with noisy answers, and reports that
show uncertainty instead of one flattering number.

## First results (December 2026 baseline)

Manual mode, 17 neutral discovery questions, each asked once in a fresh session on Dec 14, 2026.
Branded questions are excluded from these numbers.

| Assistant | Named the business | Cited its website |
|---|---|---|
| ChatGPT (logged out) | 10 of 17 (95% range 36% to 78%) | 9 of 17 |
| Google AI Mode (signed in) | 1 of 17 (1% to 27%) | 1 of 17 |
| Gemini (temporary chat) | 0 of 17 (0% to 18%) | 0 of 17 |

What it showed:
- ChatGPT often listed the business first for yoga studio, San Diego and wellness SEO questions. Google AI Mode and Gemini almost never did, which matched Search Console data showing traffic from brand searches only.
- The branded checks caught ChatGPT stating prices that were not on the site. The site's pricing was rewritten in plain sentences (page copy and structured data) so assistants have the correct numbers to quote.
- Claude and Perplexity could not be reached without signing in, so they are not in this baseline.

Next: publish one page per weak audience, re-run in January with two asks per question, and compare.

## Status (read this first)

- The detector, runner, resume logic, report math and response parsers are
  covered by 39 automated tests that run offline.
- The Anthropic and OpenAI providers follow each vendor's published docs as of
  2026-12-14, but they have **not been run against the live APIs yet**. The
  first real run is the real test. If a provider errors, the run records the
  error and keeps going. Compare the request shape against the vendor docs.
- Model names in `config.yaml` are placeholders to confirm in your own console.
- Perplexity is not included. Its old Sonar chat endpoint ended on Sept 27,
  2026 and its replacement Agent API response shape was not verified. Add it
  only after reading the current docs.
- `--providers mock` produces fake data to test the pipeline. Reports from it
  are stamped MOCK DATA.

## Setup

```
pip install pyyaml pytest
export ANTHROPIC_API_KEY=...     # your own key, set in your shell, never in a file
export OPENAI_API_KEY=...
python -m pytest                 # should pass
python -m aivis run --providers anthropic,openai --dry-run   # shows call count
python -m aivis run --providers anthropic --max-calls 5      # tiny first test
python -m aivis run                                          # full run
```

Each call performs web searches and is billed by the provider. 20 questions x
3 repeats x 2 providers = 120 calls. Check current pricing and use `--max-calls`
for your first run.

## Free mode: score answers copied from the AI apps

No API keys and no cost. You (or an assistant) ask the questions in ChatGPT, Claude, Perplexity, Gemini
and so on, in clean logged-out sessions, and paste each answer into a CSV.

```
python -m aivis template --out answers.csv      # blank CSV, one row per question per AI
python -m aivis import answers.csv              # scores it and writes results/manual-<date>/report.html
```

Columns to fill: `answer` (copied exactly), `cited_urls` (links shown as sources, separated by spaces),
`date`, and `repeat` if you asked the same question more than once. Skipped rows and unanswered
questions are listed as warnings. Counting uses the same tested detector as API mode.
One-click version on Windows: download the finished sheet as CSV (its name must contain "answers"), then double-click `import-answers.bat`. It picks the newest answers CSV in Downloads, scores it, and opens the HTML report in your browser.
The person collecting answers must not score them. The code does that.

## Commands

- `python -m aivis run` asks everything and writes `results/<date>/report.html` (the readable report), plus `report.md`, `results.csv` and `raw.jsonl`.
- `python -m aivis run --run-id 2026-12-ab` resumes an interrupted run. Failed calls are retried, finished ones are not repeated.
- `python -m aivis report results/<run>` rebuilds a report from saved data.
- `python -m aivis compare results/<old> results/<new>` says whether a change is real.

## How it works

1. `questions.yaml`: the test set. `discovery` questions never name you, so they measure whether AI finds you. `branded` questions name you and are only for checking accuracy by hand.
2. `aivis/providers.py`: one small class per AI, each returning the answer text, the sources it cited, and everything its search returned.
3. `aivis/detect.py`: decides whether the answer names you (whole-phrase, case-insensitive), cites your domain (exact registrable domain, so look-alike domains do not count), and where you sit in a recommendation list. Your sister business is tracked separately so it cannot inflate the numbers.
4. `aivis/html_report.py`: a single-file HTML report with no external scripts, so it opens offline and can be attached to an email. All AI text is escaped before display.
5. `aivis/report.py`: shows every rate as "k of n" with a 95% Wilson range. `compare` only calls a change real when the ranges do not overlap.

## Limits

- Developer APIs with web search are not the same as the ChatGPT or Claude apps. Real users can see different answers, including personalized ones.
- 20 questions is a sample, not the whole market. Edit `questions.yaml` to match your real clients.
- Answers change daily. Use the same questions monthly and compare.
- Official APIs only. No scraping of consumer chat apps.
- "Named" is not "recommended well." Read the branded checks for accuracy yourself.

## Ideas for next iterations

- Add Perplexity or Gemini after verifying their current APIs.
- Hand-label 50 real answers and measure the detector's precision and recall against them.
- Track which competitor domains win each question and what those pages have in common.
