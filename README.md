# Compass Collection Ranker

Ranks the homes in a client's Compass Collection by how well each one fits the way the client wants
to live, explains every score, and writes a ready-to-paste Collection comment for each home above
your threshold.

**Guiding rule:** AI reads and interprets. A deterministic, auditable formula does all scoring.

## Quick start

```bash
pip install -r requirements.txt
ant auth login            # or: export ANTHROPIC_API_KEY=...   (needed for AI features only)
uvicorn app.main:app --port 8000
# open http://localhost:8000
```

Optional settings (environment variables):

| Variable | Default | Purpose |
|---|---|---|
| `RANKER_DB` | `ranker.db` | SQLite file path |
| `RANKER_MODEL` | `claude-opus-5-5` | Claude model for extraction and evaluation |
| `RANKER_PASSWORD` | unset | Turns on HTTP Basic auth (any username) |
| `RANKER_USE_CLAUDE` | unset | Use Claude evaluator by default even without an API key env var |

Without Claude credentials the app still works: enter criteria by hand and use the offline
**Rules** evaluator (MLS field checks plus negation, future-tense and alternative-aware phrase matching).

Run the tests: `pytest -q`

## Workflow (MVP, spec section 19)

1. **Profile** tab: create a client, paste or upload notes, emails, texts, transcripts (txt, PDF, DOCX).
2. **Extract criteria with AI**. Each criterion carries classification, 1-10 weight, source, quote,
   date, AI confidence, explicit vs inferred, alternatives, listing phrases, MLS rules and an overlap group.
   Inferred criteria arrive unconfirmed and are not scored until you tick Confirmed. Edit anything, then Save.
3. **Listings** tab: import the Collection's listings (MLS CSV/Excel export, MLS PDF report, or paste).
   Columns auto-map to standard fields; unmapped columns are kept as features; original rows are preserved.
   Duplicates merge by MLS number, then normalized address.
4. **Analyze all** (Claude or Rules evaluator). Every property is evaluated against every confirmed
   criterion with status, confidence, explanation, verbatim evidence, source, contradictions and questions.
5. **Rankings**: category (qualified / conditional / disqualified), match %, uncertainty range, mandatory
   compliance, completeness, confidence, fits, compromises, hidden gems, evidence, overrides, statuses,
   notes, prioritized listing-agent questions with a draft email.
6. **Compare** matrix, **What-if** scenarios (nothing saved), **Feedback** capture with AI-proposed
   criteria changes that you approve.
7. **Compass comments**: copy each comment into the property's comment thread in the Collection, or
   download them all as CSV. **Client report** opens a branded, printable page (Save as PDF) that excludes
   agent-only remarks, private notes and scoring internals.

## Compass integration: current approach and options

Compass has no public API, and its Terms of Use prohibit automated crawling or querying without
written permission. So this build does **not** log in to Compass or post comments automatically.

* **Now (built):** listings come in through the MLS export of the Collection's homes or by pasting the
  Collection page; comments go out through one-click copy or CSV.
* **Next, if Compass approves:** ask Compass (agent support / your regional tech contact) for written
  permission or an internal integration for reading Collections and posting comments. With that, add a
  `CompassConnector` beside `app/ingest.py` that implements `fetch_collection()` and `post_comment()`.
* **Assisted option:** a browser assistant can open each property in your own signed-in session and
  paste the comment while you watch. That is still automation of the Compass site, so get Compass's
  OK first.

## Scoring algorithm (`app/scoring.py`)

Match values: confirmed 100, probable 85, alternative 80-100 (default 90), partial 50,
with modification 35, probable miss 15, confirmed miss 0, unknown unscored.

* **Overlap groups:** criteria sharing a group have their combined weight capped at 1.5x the heaviest
  member, so first-floor primary + step-free entry + aging-in-place cannot triple count one feature.
* `estimated` = weighted mean over evaluable criteria only.
* `min` / `max` = score if every unknown turns out a miss / a match.
* **Ranking score** = unknowns filled with a neutral prior (default 50%). A thin listing cannot float to the
  top on three good facts, and a listing is not zeroed because the listing agent left fields blank.
* **Categories:** any mandatory or deal-breaker with a confirmed miss = disqualified (regardless of score).
  Unverified, partial, likely-failing or needs-modification on a gate = conditional. Ranked qualified,
  then conditional, then disqualified.
* **Questions** are ranked by how much the answer could move the score (gates count double).
* **Comments** are produced for non-disqualified homes at or above the threshold (default 70%).

## Architecture

```
app/models.py     validated schemas (criteria, listings, evaluations, scoring config)
app/extract.py    Claude: client documents -> criteria (structured output)
app/ingest.py     CSV / Excel / PDF / paste ingestion, field mapping, dedupe
app/evaluate.py   RuleEvaluator (offline) and ClaudeEvaluator (semantic, evidence-verified, cached)
app/scoring.py    deterministic scoring, categories, ranking, verification questions
app/comments.py   Compass comment text, built from the scores (no AI wording)
app/db.py         SQLite store; per-client separation; AI result cache shared across clients
app/main.py       FastAPI REST API, exports, client report
app/static/       single-page agent dashboard
```

**Why this stack:** Python + FastAPI is light to run on a laptop or a small server, Pydantic validates
every AI output against a schema, SQLite needs no setup (swap for Postgres to host for a team), and the
UI is a single static page with no build step.

**Safeguards:** imported documents and listings are wrapped as data and the model is told never to
follow instructions inside them (one sample listing contains an injection attempt; tests confirm it has
no effect). Quotes Claude cites are checked against the listing text and downgraded if not found. Missing
information is never treated as a miss. Extraction translates sensitive personal details into functional
property needs and never creates neighborhood-demographic criteria. Client deletion removes all of that
client's documents, evaluations, feedback and history. Turn on `RANKER_PASSWORD` and serve behind HTTPS
before putting client data on a shared server.

## What you need to supply

* Claude API access (`ant auth login` or an API key) for extraction and semantic evaluation.
* MLS exports of the Collection's listings, under your MLS's data-use rules.
* Compass written permission before any automated read/write of Collections.

## Adding integrations

* New listing source: return `list[Listing]` and pass it to `_attach()` in `app/main.py`.
* New AI model: set `RANKER_MODEL`, or add an evaluator class with `evaluate(listing, criteria)`.
* CRM / email: add a function that returns `{"name", "date", "text"}` documents and post them to
  `/api/clients/{id}/documents`.

## Not yet built (post-MVP)

Photo and floor-plan analysis, email/CRM connectors, automatic listing refresh, geographic analysis,
and a Compass connector (pending permission).
