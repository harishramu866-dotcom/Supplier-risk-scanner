# Supplier risk scanner — v3

Given a supplier name (and, optionally, a little context to tell it apart from
similarly named companies), produce a structured risk report covering labor,
environmental, sanctions, financial, and legal red flags, sourced from public
web search.

## Versions

| Version | What it added |
| --- | --- |
| **v1 — MVP** | The five-stage pipeline: one-shot search, single-pass extraction, rule-based scoring, an AI-written summary, and a report saved as JSON. A Streamlit dashboard to browse reports. Every stage saves its output so it can be inspected and tested alone. |
| **v2 — iterative + context** | **Iterative search:** categories that come back Unknown get new queries, up to 2 extra rounds, and the loop stops early when a round makes no progress. **Supplier context** (country, city, industry, website domain, parent company) to disambiguate similar names, with an **identity check** (Confirmed / Ambiguous / Unverified) in every report. A **New Scan tab** in the dashboard with a live trace. One shared `run_scan` function behind both the command line and the dashboard. |
| **v3 — tool-use agent** | Search and extraction are replaced by one **researcher agent** using Claude's native tool calling. The model decides what to search and when it is finished; our code only relays tool calls and enforces hard caps (20 searches, 30 model turns). The v2 loop is kept for comparison. |

## Pipeline

```
supplier name (+ optional context)
   → researcher            (v3: tool-use agent; v2: fixed search/extract loop)
   → risk scoring          (plain code, no AI)
   → report summary        (AI writes the summary and completeness note)
   → report (JSON, in reports/)
   → dashboard
```

Scoring is deliberately not a prompt: a fixed rule gives the same answer every
run and costs nothing. See `risk_scoring.md`.

## Quick start

Setup (Python 3.10+; on Windows the launcher is `py`, elsewhere use `python`):

```bash
py -m pip install -r requirements.txt
```

Create a `.env` file in the project folder with your keys. It is gitignored and
must never be committed:

```
ANTHROPIC_API_KEY=your-key
BRAVE_API_KEY=your-key
```

Start the dashboard (then open http://localhost:8501):

```bash
py -m streamlit run app.py
```

On Windows you can instead double-click `start_dashboard.bat`.

Run a scan from the command line. Only the name is required:

```bash
py -m scripts.run_iterative_scan "Acme Textiles" --country Vietnam --domain acme.vn --parent "Acme Group"
```

Run the tests. They use fakes and never call a live API, so they cost nothing:

```bash
py -m pytest -q
```

**Every scan uses paid API calls** (Anthropic and Brave). The agent keeps the
whole conversation in context, so check the first few scans' cost before running many.

## How a v3 scan works

The researcher (`risk_scanner/research_agent.py`, prompt in `research_agent.md`)
has two tools:

- `search_web(query)` — the existing Brave search; returns title, snippet and URL.
- `submit_findings(categories, identity_check)` — called once when the model is
  finished. The input is validated against the findings part of
  `risk_report.schema.json`; problems go back to the model so it can fix them.
  Code also rejects a finding whose source URL no search returned, a Flagged
  category with no findings, and a non-Flagged category that lists findings.

The model decides what to search and when to stop. Code decides only:

- **Hard caps:** at most 20 searches and 30 model turns. If one is hit, the scan
  finishes with whatever was submitted (every category Unknown if nothing was)
  and a sentence saying so is added to the report's completeness note.
- **Identity:** an Ambiguous identity sets every category to Unknown with no
  findings. With no context supplied, the identity is always Unverified.

Unknown means "could not conclude", never "clear": a category is only Clear when
relevant, reliable results were found and none show a problem.

To compare against the v2 loop, set `SCAN_RESEARCHER=loop` before starting the
command line or dashboard (PowerShell: `$env:SCAN_RESEARCHER = "loop"`).

## Dashboard

Two tabs:

- **Supplier Reports** — every report in `reports/`, with risk badges (Unknown is
  visibly distinct from Low), a filter, and a detail view with the summary,
  completeness note, identity badge, the context used, and each category's
  findings with confidence and source links. Reports saved before the identity
  check existed still display.
- **New Scan** — enter a name and optional context, run a scan, and watch the
  trace live. Only one scan can run at a time. A failed scan shows a plain
  message and saves no report.

## Folder structure

```
supplier-risk-scanner/
├── README.md
├── app.py                        — Streamlit dashboard
├── start_dashboard.bat           — double-click launcher (Windows)
├── risk_report.schema.json       — the JSON shape every report follows
├── search_agent.md               — v1/v2 prompt: what queries to run
├── extraction.md                 — v1/v2 prompt: turn results into findings
├── research_agent.md             — v3 prompt: the researcher agent (generated from the code)
├── report_summary.md             — prompt: write the plain-English summary
├── risk_scoring.md               — the scoring rule (plain code, not a prompt)
├── risk_scanner/
│   ├── research_agent.py         — v3 researcher agent
│   ├── iterative_scan.py         — v2 search/extract/retry loop (kept for comparison)
│   ├── pipeline.py               — run_scan: the one entry point for CLI and dashboard
│   ├── search_agent.py           — Brave search + v1 query generation
│   ├── extraction.py             — v1/v2 extraction, per category
│   ├── scoring.py                — risk scoring (no AI)
│   ├── report.py                 — summary + report assembly and saving
│   ├── identity.py, context.py   — identity check and supplier context
│   ├── scan_runner.py            — runs one scan at a time for the dashboard
│   └── validation.py             — schema validation
├── scripts/                      — command-line entry points
├── tests/                        — unit tests (no live APIs)
├── reports/                      — finished reports, read by the dashboard
└── output/                       — intermediate output of each scan
    └── agent_runs/               — every search the v3 agent ran, with results
```

## Where AI is used

| Stage | AI? |
| --- | --- |
| Researcher (v3 agent; v2: search + extraction) | Yes — `research_agent.md` (v2: `search_agent.md`, `extraction.md`) |
| Identity check combining, hard caps, validation | No — plain code |
| Risk scoring | No — `risk_scoring.md` is plain if/else |
| Report summary | Yes — `report_summary.md` |
| Dashboard | No — renders the JSON, no reasoning |

## Build order (v1, for reference)

1. Get `risk_report.schema.json` finalized — everything else targets this shape.
2. Wire up the search step — test it standalone, print raw results.
3. Wire up extraction — feed it the search results, check the output validates against the schema.
4. Implement `risk_scoring.md` as plain code — no AI call.
5. Wire up `report_summary.md` last — by then you have clean structured data to summarize.
6. Dashboard reads the JSON reports from disk — no new logic, just display.

Test each stage in isolation before chaining them — much easier to debug a bad
extraction than a bad end-to-end run.
