# Coordo

AI-powered construction assurance: checks a project's schedule, submittals, and procurement
data for conflicts between parties before they become expensive field problems.

Detection is deterministic Python. The LLM only explains conflicts that code already found.

## Quick start

Requires Docker Desktop.

```bash
cp .env.example .env    # add ANTHROPIC_API_KEY for live AI explanations
docker compose up --build
```

- Web: http://localhost:3000
- API docs: http://localhost:8000/docs

See [CLAUDE.md](CLAUDE.md) for architecture and conventions.
