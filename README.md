# llm-chat

Minimal local web UI for an OpenAI-compatible LLM server ([oMLX](https://github.com/jundot/omlx) or LM Studio). It has two views:

- **Chat**: chat with a local model and see prefill and generation speed per reply.
- **Decision**: ask a model typed questions (yes/no, choice, score) and get probabilities instead of text, through oMLX's decision APIs. JEV-style decision models work this way.

It is meant for **testing**: trying models, decoding settings and decision questions by hand, and getting a `curl` command to call the same API from your own code.

- [Run](#run)
- [Chat view](#chat-view)
- [Decision view](#decision-view)
- [Settings](#settings-environment-variables)
- [Limitations](#limitations)

## Run

1. Start the LLM server on `http://localhost:1234` (oMLX: `~/.omlx/bin/omlx start`; or LM Studio).
2. Start the app:

   ```bash
   cd llm-chat
   export OMLX_API_KEY=<your oMLX key>   # any text works for LM Studio
   uv run app.py
   ```

3. Open http://localhost:8090

To reach it from another machine or app on the network, start it with `HOST=0.0.0.0 uv run app.py` and open `http://<this Mac's IP>:8090` (IP: `ipconfig getifaddr en0`).

Stop it with `Ctrl+C`. If port 8090 is already in use, the app is probably already running: `lsof -iTCP:8090 -sTCP:LISTEN`.

## Chat view

- **Model picker**: lists the models the server offers.
- **Streaming replies** with the model's reasoning ("thinking") in a collapsible block.
- **Metrics per reply**: prefill tokens, seconds and tokens/s (with cached tokens), generation tokens (including thinking), seconds and tokens/s, time to first token, total time. Taken from oMLX's timing fields; estimated on other servers.
- **Decoding panel** (right): shows the server's defaults for the selected model (from `~/.omlx/model_settings.json`, the global `sampling` settings and `/v1/models/status`). Only the values you type are sent: temperature, top_p, top_k, min_p, presence and repetition penalty, max tokens, reasoning effort. Also shows context window, MTP (DSpark) state and whether the model is loaded.
- **Saved chats**: each chat is a JSON file in `chats/`, listed on the left (newest first; click to open, ✕ to delete).
- **Copy** button per message (answer only).
- **Browser session**: the open chat, model, decoding fields and unsent draft survive a reload. "Clear cache" forgets them; chats on disk stay.

## Decision view

Click **Decision** in the header. Needs oMLX ≥ 0.8.1.

| API | Endpoint | Format | Question types |
|---|---|---|---|
| System One | `/v1/systemone` | TypeSafe System One, the API of the JEV decision model | yes/no (`noul`), choice, score |
| OpenAI Decisions | `/v1/decisions` | OpenAI Decisions API | yes/no (`predicate`), choice, score |

oMLX answers both with any chat model: it lists the options under letters, prefills the answer, and reads the next-token probabilities of the letters. One loaded model serves chat and decisions at the same time; nothing is deployed twice.

- **Input**: text, plus optional images (choose files). Images need a vision model, e.g. Inkling-2-Mini.
- **Questions**: one row each: name, type, question text, and options one per line (choice: unordered; score: lowest first). The boxes show example hints for each type.
- **Question types**:
  - **yes/no**: probability that a statement is true. Each yes/no question is independent, so values do not add up to 1 across questions.
  - **choice**: one option out of several; probabilities add up to 1.
  - **score**: a level on an ordered scale; `score` is the probability-weighted level index (0 = first level).
- **Results**: one card per question with probability bars, the sum, `confidence`, and the round-trip time. "Raw request / response" shows the exact JSON.
- **How to call this API**: a copyable `curl` command built from the form, for text only or with images (read from files with `base64`; click a thumbnail to save an image under the name the command uses).
- **Examples**: "Text example" (message sentiment, bug report, urgency) and "Image example" (a generated red circle).
- The form is kept in the browser (not the images). Decisions are not saved to `chats/`.

Measured with Inkling-2-Mini on a MacBook Pro M3 Max (36 GB): about 200–250 ms per request once the model is loaded; the first request also loads the model (a few seconds).

## Settings (environment variables)

| Variable | Default | Meaning |
|---|---|---|
| `LLM_URL` | `http://localhost:1234/v1` | Base URL of the OpenAI-compatible server |
| `OMLX_API_KEY` | (empty) | Bearer key sent to the server; stays on the server side, the browser never sees it |
| `PORT` | `8090` | Port of this app |
| `HOST` | `127.0.0.1` | Bind address; `0.0.0.0` = reachable from other machines |
| `CHAT_DIR` | `./chats` | Folder for saved chats |

## Limitations

**App**

- No login. With `HOST=0.0.0.0`, anyone on the network can use your models (with your API key) and read or delete saved chats. Use it on trusted networks only.
- Single user; no markdown rendering; chats are plain JSON files.

**Decision view**

- oMLX only (≥ 0.8.1). LM Studio has no decision endpoints.
- **No GGUF models**: oMLX serves GGUF through an external engine that does not expose next-token probabilities, so decision requests fail. The same applies to distributed (multi-Mac) and diffusion models. Use MLX models.
- Images: vision models only; base64 data only (no http URLs); not saved.
- Probabilities are normalized, not calibrated: values near 0 or 1 can be overconfident. Measure on labelled examples before relying on them.
- oMLX limits per request: at most 200 questions (OpenAI allows 400), 255 choices, 10 score levels.
- Differences from the reference APIs: System One `assets` (named images) is not supported (oMLX uses its own `images` field); in OpenAI Decisions, `true` and `"true"` count as the same choice, `instructions` is text only, and `usage` has only input/output tokens.
- oMLX's prefix (KV) cache is always used by decision requests; the `X-oMLX-Cache-Store: off` header has no effect on them.
- Text completions with probabilities (`/v1/completions` with `logprobs`) need the branch `feat/completions-logprobs` of [serkanmulayim/omlx](https://github.com/serkanmulayim/omlx) until it is merged upstream; the Decision view does not need it.
