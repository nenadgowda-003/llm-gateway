# LLM Gateway

One OpenAI-compatible endpoint in front of several LLM providers. Apps call a model *group* (`smart`, `fast`, `local`), and the gateway handles provider keys, retries, fallbacks, per-app budgets and spend tracking.

Built with [LiteLLM proxy](https://docs.litellm.ai), Postgres and [Ollama](https://ollama.com), deployed with Docker Compose on a self-hosted Linux server.

## Why

Teams that call LLM providers directly end up with:
- API keys copied into every app,
- outages and rate limits surfacing as errors to users,
- no idea which app or team is spending what,
- code tied to one provider.

The gateway fixes all four in one place, without changing app code beyond the base URL.

## How it works

```mermaid
flowchart LR
  A1[Support bot] -->|virtual key, $ budget| G
  A2[n8n workflows] -->|virtual key, $ budget| G
  A3[Internal tools] -->|virtual key, $ budget| G
  G[LiteLLM gateway :4000] -->|smart| P1[Gemini]
  G -->|fast| P2[Groq]
  G -->|local, last resort| P3[Ollama on this server]
  G --- DB[(Postgres: keys, budgets, spend logs)]
  P1 -. fails or rate-limited .-> P2 -. fails .-> P3
```

| Group | Provider | Falls back to |
|---|---|---|
| `smart` | Gemini 3.5 Flash-Lite (free tier; set Flash or Pro with a paid key) | `fast`, then `local` |
| `fast` | Qwen3.8 27B on Groq | `local` |
| `local` | Qwen 2.5 1.5B on Ollama (no API key, no cost) | — |

Reliability settings (`config.yaml`): 2 retries per call, a 20 s timeout on Gemini (60 s elsewhere), and a deployment that fails twice is skipped for 30 s.

## Admin UI

The three model groups, each with its provider and per-token price:

![Model groups in the LiteLLM Admin UI](screenshots/models.png)

One virtual key per demo run, each with its own $1 budget, live spend and allowed models:

![Virtual keys with budgets and spend](screenshots/virtual-keys.png)

Spend, requests, tokens, latency and success rate across all keys:

![Usage dashboard](screenshots/usage.png)

## Features

- **One API, many models**: OpenAI-compatible, so existing SDKs and n8n's OpenAI node work unchanged.
- **Automatic fallback**: an outage, rate limit or missing key never reaches the caller.
- **Virtual keys per app or team**, each with its own budget and allowed models. Provider keys stay on the server.
- **Spend tracking** per key, team and model, in the Admin UI at `/ui`.
- **Local last resort**: a small model on the server keeps answering even with no internet provider available.
- **Hardened container**: read-only filesystem, all Linux capabilities dropped, Postgres not exposed to the network.

## Quickstart

```sh
cp .env.example .env        # set the master key, salt key, DB password and provider keys
docker compose up -d
./scripts/pull-local-model.sh
GATEWAY_URL=http://localhost:4000 LITELLM_MASTER_KEY=<your master key> python3 scripts/demo.py
```

Call it like OpenAI:

```sh
curl http://localhost:4000/chat/completions \
  -H "Authorization: Bearer <virtual key>" -H "Content-Type: application/json" \
  -d '{"model": "smart", "messages": [{"role": "user", "content": "Hello"}]}'
```

Model names change often: check each provider's current model list and set `GEMINI_MODEL` / `GROQ_MODEL` in `.env`.

## Demo results

Run on 2 Dec 2026, on the self-hosted server (Intel i5-7200U, 8 GB RAM, no GPU used), using `scripts/demo.py`:

```
asked for answered by                  retries fallbacks  secs    cost $  reply
smart    gemini/gemini-3.5-flash-lite       0         0   1.2  0.000079  An LLM gateway acts as a centralized proxy that manages, sec
fast     groq/qwen/qwen3.8-27b              0         0   0.9  0.000203  An LLM gateway acts as a unified middleware layer that manag
local    ollama_chat/qwen2.5:1.5b           0         0   1.8  0.000000  An LLM gateway acts as a communication interface for low-lat

Spend on this key: $0.000282 of $1.00 budget
```

Across 4 normal runs: `smart` answered in 0.9–2.1 s, `fast` in 0.2–0.9 s, `local` in 1.1–2.4 s. Costs are LiteLLM's list prices; these free-tier keys weren't billed.

### Fallbacks under real failures

Each of these failures happened during testing; none were simulated.

| What happened | What the app got |
|---|---|
| No provider keys set yet | Every group was answered by the local model (`smart` in 10.5 s, `fast` in 1.5 s) |
| Gemini Flash overloaded or out of free quota (HTTP 503 / 429) | `smart` answered by Groq, 1 fallback, in 4.8 s |
| Gemini still failing, so it was in cooldown | `smart` went straight to Groq in 0.3 s; no time wasted on the failing provider |
| Gemini hanging before the 20 s timeout existed | Groq still answered, but after 117 s. The per-deployment timeout fixed this. |

In every case the caller got an answer, not an error. Afterwards `smart` was pointed at Flash-Lite, which still had free quota; it's a one-line change in `.env`.
