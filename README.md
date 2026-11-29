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

![Chat view](docs/images/chat.png)

Fields, from the top:

- **Header**
  - **Chat | Decision**: switches between the two views.
  - **Model**: the model to use; lists the models the server offers (here `Inkling-2-Mini`).
  - **New chat**: starts an empty chat.
  - **Clear cache**: forgets what the browser remembers (open chat, model, decoding fields, unsent draft). Chats on disk stay.
- **Left panel**: saved chats, newest first. Click one to open it; hover and click ✕ to delete it. Each chat is a JSON file in `chats/`.
- **Middle**: the conversation, and the **message box** with **Send** (Enter sends, Shift+Enter adds a line; Send turns into Stop while a reply streams).
  - Replies stream in; the model's reasoning ("thinking") is in a collapsible block above the answer.
  - Under each reply, a metrics line: prefill tokens, seconds and tokens/s (with cached tokens), generation tokens (including thinking), seconds and tokens/s, time to first token, total time. Taken from oMLX's timing fields; estimated on other servers.
  - **Copy** on each message copies the answer only.
- **Right panel, Decoding**: per-request decoding overrides; empty fields use the server default shown under each name. Below it:
  - **Context window**: the model's prompt limit.
  - **DSpark (MTP)**: whether speculative decoding is on for the model.
  - **Loaded**: whether the model is in memory (it loads on the first request).

## Decision view

Click **Decision** in the header. Needs oMLX ≥ 0.8.1.

| API | Endpoint | Format | Question types |
|---|---|---|---|
| OpenAI Decisions (default) | `/v1/decisions` | OpenAI Decisions API | yes/no (`predicate`), choice, score |
| System One | `/v1/systemone` | TypeSafe System One, the API of the JEV decision model | yes/no (`noul`), choice, score |

oMLX answers both with any chat model: it lists the options under letters, prefills the answer, and reads the next-token probabilities of the letters. For a chat model the two give identical answers; only the request and response format differ. One loaded model serves chat and decisions at the same time; nothing is deployed twice.

![Decision view](docs/images/decision.png)

*The result cards show the last run; the form above was edited after it (sentiment changed to yes/no, bug_report removed). Results update on the next Decide.*

Fields, from the top:

- **Header**: as in the Chat view. **Model** is the model that answers; Decision has no New chat button.
- **API**: OpenAI Decisions `/v1/decisions` (default), or System One (JEV format) `/v1/systemone`. The choice is remembered in the browser. (The screenshot was taken with System One selected.)
- **Text example / Image example**: fill the form with a working sample: message sentiment, bug report and urgency; or a generated red circle with "red circle?", "cat?" and "which shape?".
- **Input**: the text the questions are about. The box shows an example when empty.
- **Images** (Choose Files): optional pictures, shown as thumbnails with a **Remove images** button. They need a vision model, e.g. Inkling-2-Mini.
- **Questions**: one row per question:
  - **name** (left): the key of the answer, e.g. `urgency`; unique per request.
  - **type**: **yes / no**, **choice** or **score**.
    - **yes / no**: probability that a statement is true. Each yes/no question is independent, so values do not add up to 1 across questions.
    - **choice**: one option out of several; probabilities add up to 1.
    - **score**: a level on an ordered scale; `score` is the probability-weighted level index (0 = first level).
  - **question text** (wide box): the statement or question.
  - **options** (below; choice and score only): one per line; for score, lowest level first. Empty boxes show an example for the selected type.
  - **✕**: removes the question.
- **+ Add question**: adds an empty row.
- **Decide**: sends the form. The first request also loads the model (a few seconds).
- **How to call this API**: a copyable `curl` command built from the form, for text only or with images (read from files with `base64`; click a thumbnail to save an image under the name the command uses). Shows what is missing when a question is incomplete.
- **Result cards**: one per question, with the name, type and question text:
  - **choice**: a bar per option, the **sum** (1.000), **confidence** and the chosen **answer**.
  - **yes / no**: one bar, **P(yes)**.
  - **score**: a bar per level, the **sum**, **confidence** and the **score**.
- Below the cards: the round-trip time and input tokens; **Raw request / response** shows the exact JSON.

The form is kept in the browser (not the images). Decisions are not saved to `chats/`.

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
- Decision requests never think: oMLX prefills the answer, so reasoning models answer without reasoning first (questions that need calculation can come out confidently wrong).
