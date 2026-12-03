# Quality evals

`backend/evals/quality.py` measures how good the library's notes are. It is an
[Inspect AI](https://inspect.aisi.org.uk/) task: an independent LLM judge reads each sampled item's own sources
(transcript, on-screen text, caption, article text, up to 4 keyframes) next to the notes Scrollback wrote, and scores
them on a fixed rubric.

It **only reads** the database. Every connection is opened with `SET default_transaction_read_only = on` and checked
before the first query. It runs plain `SELECT`s on named columns and never commits. Nothing in the library changes.

## What it scores

Each item gets a 1-5 score on each dimension. A dimension that doesn't apply scores 0, which counts as n/a and is
left out of the means.

| Dimension | Question |
|---|---|
| `title` | Accurate and specific to this item? |
| `summary` | Faithful to the sources, and captures the main point? |
| `insight_specificity` | Are the insights concrete and self-contained, or vague filler? |
| `insight_grounding` | Is every insight supported by the sources? |
| `insight_usefulness` | Worth remembering months later? Are the recall questions good? |
| `tags` | Concept tags you'd filter by, with no generic tags or names? |
| `topic` | Does the subject shelf fit what the item is about? |
| `collections` | Do the AI-suggested collections fit your collection descriptions? |
| `craft` | For videos only: is the "how it was made" analysis right and specific? |

`overall` is the mean of an item's applicable dimensions. It is also reported per item kind (`instagram`, `web`,
`youtube`, …). Each verdict also lists the judge's failure modes (`hallucinated_detail`, `vague_insight`,
`generic_tags`, …) and the single worst problem.

The sample is stratified: up to `n` ready items, split between kinds in proportion to the library, with at least
one item of each kind. It is reproducible for a given `seed`.

## Run it

From `backend/`:

```bash
# Judge with your configured AI_PROVIDER (its "pipeline" model), like the rest of the app
uv run inspect eval evals/quality.py -T n=20

# Use a different task model from your provider: fast | ask | pipeline, or pick a model explicitly
uv run inspect eval evals/quality.py -T n=20 -T judge=scrollback/fast
uv run inspect eval evals/quality.py -T n=20 -T judge=scrollback/pipeline:claude-opus-4-1

# Or use any model Inspect supports directly, with its own API key env var
uv run inspect eval evals/quality.py -T n=20 --model-role grader=openai/gpt-4.1
uv run inspect eval evals/quality.py -T n=20 -T judge=anthropic/claude-sonnet-4-5
uv run inspect eval evals/quality.py -T n=20 -T judge=ollama/llama3.2
```

Inspect's own providers need their SDKs. `openai` (which also covers `ollama/…` and other OpenAI-compatible
servers) is already installed. For others, add the SDK first, for example `uv add anthropic` or `uv add google-genai`.
The `scrollback/…` judge needs nothing extra.

Task options (`-T name=value`):

| Option | Default | Meaning |
|---|---|---|
| `n` | `20` | How many items to sample |
| `seed` | `7` | Sampling seed |
| `judge` | `scrollback/pipeline` | The judge model. `scrollback/<task>[:<model>]` uses Scrollback's own provider layer (any `AI_PROVIDER`: Claude / Codex / Antigravity / Gemini / Copilot CLIs or the LiteLLM API). Anything else is an Inspect model name. |
| `database_url` | `DATABASE_URL` from `backend/.env` | The database to read. Inspect logs task options, so the URL ends up in the log. Prefer the default over passing a URL with a password. |
| `data_dir` | `DATA_DIR` from `backend/.env` | Where item keyframes live |

`--model-role grader=…` takes precedence over `-T judge=…`, but it only accepts models Inspect knows. For the
`scrollback/…` judge, use `-T judge=`, because Inspect resolves `--model-role` before it loads the task file that
registers the `scrollback` model API. You don't need `--model`: the notes under test already exist, so the task
generates nothing and runs with `--model none`.

Useful Inspect flags: `--limit 5` (first 5 samples), `--max-connections 2` (go easier on a rate-limited plan),
`--log-dir logs/quality`, `--display plain`.

## Read the results

Inspect writes one `.eval` log per run to `backend/logs/`, which is git-ignored.

```bash
uv run inspect view                              # browse runs, per-sample verdicts, reasons and the judge's raw reply
uv run python evals/quality.py                   # Markdown summary of the newest run: means, by kind, failure modes, worst 5
uv run python evals/quality.py logs/<file>.eval  # ... of a specific run
uv run inspect log convert logs/<file>.eval --to json --output-dir /tmp/quality   # raw JSON
```

If the judge fails on an item (timeout, rate limit), that item is marked as an error and skipped. If more than half
the items fail, the run aborts. If the judge replies in the wrong format, the item stays in the run with no score,
and the reason is in its explanation.

## Try it without spending anything

Point it at the demo database with Inspect's mock model. The pipeline runs end to end, but the mock's replies aren't
valid verdicts, so every item comes back unscored:

```bash
uv run inspect eval evals/quality.py -T n=3 \
  -T database_url=postgresql+psycopg://reel:reel@localhost:5433/reel_demo \
  --model-role grader=mockllm/model
```

`backend/tests/test_eval_quality.py` runs the full task against a mock grader that returns real verdicts.
