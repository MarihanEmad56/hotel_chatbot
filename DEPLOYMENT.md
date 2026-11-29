# Run locally

1. Create a Python 3.12 environment and install `requirements-dev.txt` (or `requirements.txt` for runtime only).
2. Set `DATABASE_URL` to PostgreSQL, or provide `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, and `DB_PASSWORD` in `.env`.
3. Set `LLM_PROVIDER=ollama`, `OLLAMA_BASE_URL`, and `OLLAMA_MODEL` for Ollama, or set `LLM_PROVIDER=openai`, `OPENAI_API_KEY`, and `OPENAI_MODEL` for the managed OpenAI API.
4. Run `alembic upgrade head`, then `uvicorn app.main:app --reload`.
5. Open `http://127.0.0.1:8000`.

Run the suite with `python -m pytest -q -p no:cacheprovider`.

The web interface and API use the same origin. The browser never receives database credentials or model keys. `LLM_TIMEOUT_SECONDS` controls the model request timeout; SQL statement logging is off unless `SQL_ECHO=true` is explicitly set.

# Render deployment

`render.yaml` describes a Docker web service, managed PostgreSQL, migration step, and private environment variables. Create a Render Blueprint from this repository, then enter an OpenAI API key when prompted for `OPENAI_API_KEY`. Render will provide a public HTTPS URL after both services become healthy. This account action and key are required; they are not available in this workspace, so no public deployment URL has been created or verified here.

Before deployment, provide official production hotel content and review the currently loaded database records. The app returns database-backed information; development records should not be exposed as official hotel claims. No reservation creation, payment, cancellation, or modification workflow exists.
