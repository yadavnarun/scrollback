# The knowledge graph: connections, themes, the graph view, and Obsidian

Every save sits in one graph with three kinds of things in it:

- **saves**: everything you saved;
- **research**: the papers, people, tools, ideas and claims your saves mention, written up by [Deeper](research.md);
- **names**: people, tools and places several saves mention by name.

They are linked in these ways:

| Edge | Comes from |
|---|---|
| **Connection** (typed) | The connect step compares a new save with its nearest saves and with saves that mention the same researched things. The model keeps only real connections, explains each in a sentence, and gives it a kind: `same_idea`, `builds_on`, `example_of`, `contradicts`, `same_subject` or `related`. Connections made before kinds existed get a kind read from their sentence. |
| **Mentions** | A save → a research note about something it mentions, with the check ("checks out", "more to it", "sources disagree"). |
| **Found from** | A research note → the notes found by going deeper from it. |
| **Similar** | Each save's two closest saves by meaning, when they are clearly closer than usual (top 10% of all pairs). |
| **Named** | A save → a name it shares with other saves. A name on more than 25 saves is left out because it tells you nothing ("YouTube"). |

## Themes

Topics are what a save is *about*, one at a time. Themes are what your library *adds up to*. They are found from
the whole graph, not from words alone:

1. **Tidy tags.** Tags whose embeddings are nearly identical, or whose spelling differs only in case or punctuation, are
   offered to the model as groups. It merges only true synonyms ("ML" and "machine learning" yes; "sleep" and
   "insomnia" no). Merges are remembered (`tag_aliases`) and applied to new saves as they are understood.
2. **Build a weighted graph** of saves:
   - meaning: k-nearest neighbours of the mean summary and insight embedding, scaled so that the median pair is 0;
   - explained connections, weighted by kind;
   - shared research notes;
   - shared names and tags, discounted when many saves share them.
3. **Cluster** with Louvain (fixed seed, so results are stable). A theme with more than 14 saves is split again into
   sub-themes. Groups of fewer than 3 saves stay unthemed.
4. **Name** each new theme with the model. A theme that kept most of its members (Jaccard ≥ 0.6) keeps its name, so
   names don't churn every time you save something.

Themes are rebuilt in the background once 5 new saves have been processed since the last build, or straight away from
**Browse › Topics › Themes › Regroup**. Each person gets their own themes, built over everything they can see.

## In the app

- **Graph** (`/graph`, or the graph button on Browse):
  - saves are coloured by theme, research notes are amber diamonds, names are rings;
  - drag to pan, pinch or scroll to zoom, tap a dot to see what it is and how it connects;
  - filter by theme or by name, and turn research or names on and off.
- **Neighbourhood**: on an item or research page, a small graph of what it connects to. "Graph" opens the full
  neighbourhood (`/graph?focus=reel:12`).
- **Themes**: listed above Topics in Browse. Each theme page shows its sub-themes and saves, with a link to the theme
  on the graph.
- **Connected**: each connected save says what kind of connection it is, or which researched things both mention.

## Ask, along the graph

Ask searches your saves as before. Then, from the best four matches, it also reads:

- up to 2 of their explained connections that the search didn't find;
- up to 4 of their Deeper research notes, ranked by how close they are to the question.

These come to the model as `connected` and `deeper` sources. It uses them to add depth or the real numbers, and says
when the research disagrees with a save. A research citation opens the note, with a second button for the save that
led to it.

## Obsidian

Settings › Pipeline › Obsidian › **`export.obsidian_dir`**: point it at a folder inside your Obsidian vault, for
example `~/Obsidian/Vault/Scrollback`. Scrollback keeps that folder in sync: hourly, and on demand with **Sync now**.

**In Docker** the containers can't see your home folder, so bind-mount the vault into `api` and `worker` and point
`obsidian_dir` at the path inside them:

```yaml
# docker-compose.override.yml
services:
  api: {volumes: ["~/Obsidian/Vault:/vault"]}
  worker: {volumes: ["~/Obsidian/Vault:/vault"]}
```
```yaml
# config/scrollback.yaml
export:
  obsidian_dir: /vault/Scrollback
```

On Linux, also set `PUID` / `PGID` in `.env` to your own (`id -u` / `id -g`) so the containers can write there and
the notes stay yours. Then `docker compose up -d`.

```
Scrollback/
  Scrollback.md     start here: themes, topics, counts
  Items/            one note per save: summary, key points, your notes, Deeper, Connected (typed), transcript
  Deeper/           one note per research note: cited body with live links, facts, the saves that mention it
  Themes/           what each theme is, its sub-themes and saves
  Topics/  Names/   hubs that make Obsidian's graph view useful
  Digests/  Media/  Pending.md
```

Everything is `[[wiki-linked]]` with unique note names, so Obsidian's graph view, backlinks and local graph work
without extra setup. The sync is careful with your notes:

- It records what it wrote in `.scrollback-sync.json`.
- A note you edited in Obsidian is never overwritten.
- A file of yours that has the same name as one of Scrollback's is left alone.
- A note is deleted only when its save is gone from Scrollback and the note is exactly as Scrollback wrote it.

The **Export** zip (Settings) is the same vault, as a one-off download.
