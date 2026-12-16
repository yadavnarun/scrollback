# Deeper: every save is a seed

A reel mentions a paper. A thread name-drops a tool. A video makes a claim about your health. **Deeper** takes what a
save mentions, looks each thing up on the web, and writes a short, cited note about it, called a *node*, that hangs off
the save.


## What you get

On every item page, under **Deeper**:

- **One node per thing worth knowing.** A node can be a paper, a book, a person, an organisation, a tool, an idea, an
  event, a place or a claim. Each node has a short explainer, key facts and the sources it was written from. Every
  sentence cites a source.
- **A check against what the save said.** Each node says how its sources compare with the save: *Checks out*,
  *More to it* (the real number, the missing caveat), *Sources disagree* or *Not covered by sources*.
- **A graph, not a pile.** Nodes are shared between saves. Two reels citing the same paper meet at one node, and the
  node page lists every save that mentions it and what each one said.
- **Go deeper.** Each node suggests where to go next (the study behind it, the person who coined it, the competing
  tool). **Go deeper** researches those leads and hangs the results off the same saves, as far as you want to go.
- **Search and Ask use it.** A save's nodes are indexed with it. Searching "hemocyanin" finds the octopus reel that
  never said the word, and Ask can answer from what the sources added.

## How it works

```mermaid
flowchart LR
  S[save] --> P["plan<br/>(what's worth looking up)"]
  P --> R{"fresh node<br/>already?"}
  R -- yes --> L[link]
  R -- no --> G["gather<br/>OpenAlex · web search · Wikipedia"]
  G --> W["write<br/>(cited note, facts, check, leads)"]
  W --> L
  L --> I[re-index the save]
```

1. **Plan.** The fast model reads the save (title, summary, key points, transcript and text) and picks up to
   `max_nodes` specific things. It skips generic words and the platform itself.
2. **Reuse.** A node researched for an earlier save is reused for `refresh_days`. Nodes are keyed by DOI, arXiv id,
   Wikipedia article, or kind and name, so "the transformer paper" and "Attention Is All You Need" end up as one node
   once the DOI is known.
3. **Gather.**
   - Papers are looked up in [OpenAlex](https://openalex.org): title, authors, venue, citations and abstract, plus
     the full text from arXiv when the paper is there.
   - Everything else goes to web search, and the pages are read with the same link reader saves use (trafilatura, plus
     the GitHub, arXiv and Wikipedia readers).
   - When web search comes back thin, Wikipedia's own search fills in.
   - Claims also get abstracts of the most relevant studies.
   - Social feeds are skipped as sources.
4. **Write.** The fast model (`writer: fast`; `pipeline` for your strongest one) writes the note using only those
   sources, with `[n]` citations. It also writes the check against what the save said, and leads for going deeper. If
   none of the sources is really about the thing, no node is made.

Things are gathered and written side by side, `concurrency` (3) at a time. Research runs as a low-priority background
job, after the save is ready, so it never slows a save down. It used to take about 90 seconds per save, one thing after
another with the pipeline model; with the defaults it's about a quarter of that.

## Configure

Set these in **Settings › Pipeline › Deeper** or in `scrollback.yaml`:

```yaml
research:
  mode: auto          # auto = every new save; manual = only when you tap Go deeper; off = never
  max_nodes: 5        # most things researched per save
  sources_per_node: 3 # web pages read for each thing
  daily_limit: 40     # most saves researched automatically per day (Go deeper is never limited)
  refresh_days: 90    # how long a node is reused before it is looked up again
  writer: fast        # model that writes each note: fast (ai.models.fast) or pipeline (your strongest)
  concurrency: 3      # things researched at the same time (1 = one after another)
  engine: ddgs        # ddgs (no key), searxng, or a searcher plugin's name
  searxng_url: null   # your SearXNG, with JSON output enabled
```

- **Research earlier saves** (in the same section, owner only) queues the 25 newest saves that were never researched.
  Tap it again for more.
- Optional: `OPENALEX_API_KEY` in `backend/.env` (`.env` in Docker) gives paper lookups their own free daily budget.

**Privacy.** Research sends short search queries about your saves to the search engine (by default the public
engines that [ddgs](https://github.com/deedy5/ddgs) rotates through) and to OpenAlex and Wikipedia, then fetches the
pages it finds. To send web searches through your own [SearXNG](https://github.com/searxng/searxng) instead, set
`engine: searxng` (OpenAlex and Wikipedia are still asked). To send nothing, set `mode: off`.

**Cost.** Each researched save uses one call to plan and one per node, all with the fast model by default
(`writer: pipeline` moves the notes to the pipeline model). With the defaults that is up to 6 calls per save, none of
them to the strongest model.

## Extend

- **Your own search backend:** register a class in the `scrollback.searchers` entry-point group with
  `search(query, n) -> list[Hit]`, then set `research.engine` to its name (see [extending.md](extending.md)).
  `ddgs` and `searxng` are the built-ins; a name no installed plugin provides is rejected when the config is
  loaded.
- **Different notes:** override `research_plan.j2` or `research_node.j2` in your prompts folder.

## API

| | |
|---|---|
| `GET /api/reels/{id}/deeper` | research status and the save's nodes (also in `GET /api/reels/{id}` as `deeper`) |
| `POST /api/reels/{id}/research` | research the save (again); editors only |
| `GET /api/nodes/{id}` | a node: note, facts, sources, the saves that mention it, what was found from it |
| `POST /api/nodes/{id}/research` | go deeper from a node |
| `POST /api/research/backfill` | `{limit}`: queue research for saves never researched (owner) |

A node is visible to anyone who can see one of the saves it hangs off.
