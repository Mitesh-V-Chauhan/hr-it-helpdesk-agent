# HR and IT helpdesk agent

Ask a question about company policy, your own records or a ticket, by typing or speaking. Answers show the text they come from. When the policies don't cover something, the agent says so.

- **Policy questions** are answered from a vector database, with sources.
- **Employee questions** go to Postgres through an MCP server that acts as the signed-in employee.
- **Tickets** are created only after you say yes.
- **Voice** uses the same agent and the same guardrails as text. Speech runs on your computer.

All people, policies and numbers are invented.

## The idea behind it

A language model can be talked into things, so it never decides who may see what. The signed-in employee's ID travels in a signed token that the model never sees. Postgres checks it on every row. If an attack fools the model completely, the database still returns nothing.

```mermaid
flowchart LR
    B[Browser: text or voice] -->|signed login token| W[Web API]
    W --> A[LangGraph agent]
    A --> Q[(Qdrant: policies)]
    A --> L[Language model]
    A -->|signed 60 s token| M[MCP server]
    M -->|row-level security| P[(Postgres)]
```

```mermaid
flowchart TD
    I[Message, or speech turned into text] --> C{Known attack, empty or too long?}
    C -->|yes| X[Fixed reply]
    C -->|no| R{Model sorts the request}
    R -->|attack, off topic, greeting| X
    R -->|policy| F[Search policies]
    R -->|both| F
    R -->|employee record| T[MCP tools]
    R -->|ticket| D[Draft ticket] --> Y{Employee says yes?}
    Y -->|yes| K[create_ticket]
    Y -->|no| X
    F -->|both| T
    F --> S[Write answer from numbered sources]
    T --> S
    S --> V{Cites real sources? Every number in them?}
    V -->|no, first time| S
    V -->|no, second time| N[Say it isn't in the policies]
    V -->|yes| O[Remove personal data, then reply]
```

## Test questions and real answers

<!-- results -->
<!-- end results -->

Every question, including the ones it got wrong, is in [evals/results.md](evals/results.md).

## Run it

### Docker

```bash
cp .env.example .env
```

Put a secret in `AUTH_SECRET` (`openssl rand -hex 32`), then:

```bash
docker compose up --build
```

Open http://localhost:8000. The first start downloads about 1.6 GB of models.

> The Compose file passes `docker compose config`, but I have not run the full stack in containers. My laptop had too little disk space. Everything below ran without Docker.

### Without Docker

You need Python 3.11 to 3.13, [uv](https://docs.astral.sh/uv/), Postgres and a [llama.cpp](https://github.com/ggml-org/llama.cpp) server, or any OpenAI-compatible endpoint. Set `AUTH_SECRET` and the database URLs in `.env` first.

```bash
uv sync
uv run python -m helpdesk.setup_db
```

Then start each of these in its own terminal:

```bash
llama-server -hf unsloth/Qwen3.5-2B-GGUF:Q4_0 --no-mmproj --port 8080 -c 8192 --reasoning off
```

```bash
uv run python -m helpdesk.mcp_server
```

```bash
uv run uvicorn helpdesk.api:app --port 8000
```

`setup_db` deletes and recreates the `helpdesk` database each time.

### Tests and evaluation

```bash
uv run pytest
```

```bash
uv run python -m evals.run
```

The tests use the real MCP server, Postgres, search index and speech models, with scripted model replies so they are exact. The evaluation uses the real language model.

## How each requirement is met

| Requirement | Where | Notes |
|---|---|---|
| Agent framework | `helpdesk/agent.py` | LangGraph, with a pause for ticket confirmation |
| RAG with sources | `helpdesk/retrieval.py` | One chunk per policy section, bge-small and BM25 vectors in Qdrant |
| Postgres through MCP | `helpdesk/mcp_server.py`, `db/` | Six tools, typed inputs and outputs |
| Block prompt injection | `helpdesk/guardrails.py`, `agent.py` | Patterns, then the model's own check, then database permissions |
| Redact personal data | `helpdesk/guardrails.py` | Emails, phones, PAN, Aadhaar, cards and salaries. Phone, PAN and salary columns can't be read by the MCP server at all |
| Refuse other topics | `agent.py` | |
| Ten test questions | above, `evals/` | Plus extra cases |
| Voice | `helpdesk/voice.py` | faster-whisper and Kokoro, both local |
| Ticket tool (bonus) | `create_ticket` | Writes to Postgres. A repeated request can't make a second ticket |
| Compose and `.env.example` | repository root | |

## Choices worth explaining

**Same reply for "not allowed" and "does not exist".** Otherwise anyone could discover valid employee IDs by guessing.

**Managers see their direct reports, HR sees everyone, tickets are private to their owner.** The rule lives in one SQL function, `can_view`.

**The answer is checked before anyone sees it.** It must cite a source that exists, and every number in it must appear in the cited sources. It gets one retry, then the agent says it couldn't find the answer.

**Hybrid search, with a caveat.** Embeddings alone rank paraphrased questions better. Adding BM25 ranks exact terms like "Corp-Guest" better. Both put the right section among the four the model reads equally often, so I kept both and measured each.

**Spoken employee IDs.** People say "E one oh two". A small step turns that into `E102` before the agent sees it.

## Known limits

- Sign-in is a demo. `DEMO_LOGIN` lets you be any sample employee. A real deployment needs single sign-on.
- The number check can't tell when a number is real but belongs to a different rule in the same section.
- The attack patterns only know common English phrasings. The model catches some others, and permissions cover the rest.
- Names and postal addresses are not redacted.
- Conversations live in memory and are lost on restart.
- The policies are short and few. Search settings would need measuring again on real documents.
- Speech is English only, and replies play after the whole answer is ready.
