# Deployment

## Where the models run

The chat model needs a GPU or a hosted provider. With `llama3.2` (3B), one answer took 43 seconds on a laptop CPU (Core i5-12500H) and 2.7 seconds on its 4 GB GPU, and every question needs more than one call. Embedding is different: `bge-m3` was as fast on the CPU (1.7 passages per second) as on the GPU.

So the default for production is:

- **Chat model:** a hosted provider with an OpenAI-compatible API, set with `LLM_BASE_URL`, `LLM_API_KEY` and `LLM_MODEL`. It has to support JSON schema output (`response_format`).
- **Embeddings:** `bge-m3` in Ollama, on the same server as the app.

On a server with a GPU, Ollama can run both (see below).

## One server with Docker

`docker-compose.yml` runs everything: Caddy for HTTPS, the app, Postgres, and Ollama. Plan for 4 CPU cores and 8 GB of memory. The app alone used up to 3.5 GB with the reranker and speech model loaded.

1. Point a domain at the server, and open ports 80 and 443.
2. `cp deploy/.env.example .env`, then fill in the domain, a database password and the chat model.
3. `docker compose up -d --build`. The app migrates the database at each start.
4. Check `https://your-domain/api/health`. It returns `{"status": "ok"}` when the app can reach its database.
5. Create your account, then set `ALLOW_SIGNUP=false` and run `docker compose up -d` again, unless anyone may join.

To update: `git pull`, then `docker compose up -d --build`.

With an NVIDIA GPU and the NVIDIA Container Toolkit, set the Ollama block in `.env` and start with `docker compose -f docker-compose.yml -f deploy/gpu.yml up -d --build`.

**Backups.** The volumes `database` and `papers` belong together: papers, notes and citations are in Postgres, the PDFs and the index in `papers`.

```bash
docker compose stop app
docker compose exec -T db pg_dump -U ara ara > ara.sql
docker compose cp app:/data ./ara-data
docker compose start app
```

## Other hosts

Any service that runs a container works if it offers these:

- a persistent disk, mounted at `/data`
- one instance that is always on, with 4 GB of memory
- Postgres, as `DATABASE_URL`
- HTTPS, because browsers only allow the microphone and secure cookies with it
- an embedding server: Ollama with `bge-m3`, or `EMBEDDING_PROVIDER=openai` with a provider that has it

Use `/api/health` as the health check. If you change the embedding model, the app indexes all papers again at its next start. `LINK_MIN_SIMILARITY`, which limits the pairs of notes that are compared, then needs a new value too.

## What leaves the server

| What | Where to | When |
|---|---|---|
| Questions, notes and the passages found for them | Your chat model's provider | Each question, compared pair of notes or set of approaches, unless the model runs in Ollama |
| The text of an answer | Microsoft's speech service | When someone listens to it |
| A search query | Tavily, or DuckDuckGo without a key | When a question needs the web |

Recordings are turned into text on the server and not kept.
