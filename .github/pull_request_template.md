## What and why

<!-- What does this change, and what problem does it solve? Link the issue if there is one. -->

## Checklist

- [ ] The PR title is a [Conventional Commit](https://www.conventionalcommits.org) (`feat: …`, `fix: …`), since it becomes the changelog entry
- [ ] Tests added or updated, and `(cd backend && uv run pytest -q -m "not slow")` / `(cd frontend && npm test)` pass
- [ ] Docs updated if behaviour, settings or setup changed
- [ ] A new database migration, if any, follows CONTRIBUTING.md
