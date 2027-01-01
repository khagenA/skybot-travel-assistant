# SkyBot · Agentic AI Travel Assistant

SkyBot is a Streamlit portfolio demonstration of a single travel assistant that can call application tools. Its default mode runs a complete flight-search and simulated booking workflow from synthetic fixtures. The engineering objective is to show how an assistant can combine native function calling with deterministic validation, explicit user confirmation, and repeatable evaluation.

## Run the offline demonstration

Use CPython **3.11** and [uv](https://docs.astral.sh/uv/getting-started/installation/). The reference toolchain is Python 3.11.14 and uv 0.10.3. Installing dependencies requires package access the first time. Once installed, starting and using the demo requires no internet connection or provider key.

```sh
git clone git@github.com:khagenA/skybot-travel-assistant.git
cd skybot-travel-assistant
uv sync --locked --no-dev --python 3.11
uv run --no-sync streamlit run streamlit_app.py
```

Open **http://localhost:8501**. Run the commands in this README from the repository root.

1. Search JFK to LAX using the form, or enter **Find flights from New York to Los Angeles tomorrow** in chat. The date defaults to tomorrow when omitted from a recognizable route request.
2. Choose a flight and select **Review selected flight**. Check the synthetic itinerary and demonstration passenger.
3. Select **Confirm simulated booking**. The generated `DEMO-` reference appears with the confirmation and in the session history.
4. Ask **Any deals to Miami?**, **Show Seattle reviews**, **I prefer a window seat**, or **Show my bookings**. After a successful chat search, try **Make that tomorrow** to reuse the current route.
5. Use **Reset session** to clear offers, selection, bookings, preferences, route counts, and conversation state.

The listed route pairs are available in both directions. Airport codes must be in the demo inventory, departure dates must be between today and 365 days ahead, and other pairs may have no offers. Prices, seats, routes, reviews, and deal details are authored fixtures. No personal details are required.

## Architecture

```mermaid
flowchart LR
    User[Streamlit chat and forms] --> Router[Offline rules or one model]
    Router --> Dispatch[Validate and authorize named tools]
    Dispatch --> Data[Synthetic flights, reviews and deals]
    Dispatch --> State[Session-local state]
    Dispatch -. tool observations .-> Router
    User --> Review[Select offer and review itinerary]
    Review --> Click[Explicit Streamlit confirmation]
    Click --> State
    Router --> Logs[Allowlisted JSON events to stderr]
    Click --> Logs
```

- **Native function calling.** The optional Gemini and OpenAI adapters use their SDKs directly. The model can request flight search, read a data store, save an explicitly requested preference, or recall a preference. Python validates the arguments and feeds structured observations back with the provider’s call identifiers where available. Gemini preserves native turn metadata for continuation and excludes thought parts from displayed text. This is single-agent tool orchestration.
- **Execution control.** Each turn allows six model rounds and ten requested tool calls. Repeated identical calls are suppressed, and a batch that exceeds the remaining budget is rejected before execution. The provider clients use a 12-second per-request timeout with application-layer SDK retries disabled. Errors and budget exhaustion fall back to deterministic rules. Tool-backed answers use application-generated summaries. Any free-form model guidance is marked unverified.
- **Confirmation.** No booking tool is registered. A new search clears old offers and pending confirmation, including on validation failure and empty inventory. The UI binds a random confirmation token to the current search and selected offer. Selecting a different offer revokes the previous token. The session store returns the existing reference on duplicate confirmation of the same search and offer. The simulation stops at the local booking record.
- **Memory.** A Streamlit session stores up to 24 recent user and assistant messages. LLM mode sends up to eight preceding messages and the current message. Preferences are accessed by explicit recall and storage tools. Route counters appear in the sidebar. Preferences and route counts are not interpolated into the system prompt. Transcripts and records live in memory only, with no disk retention or cross-session queries.
- **Observability.** Application events write JSON lines to stderr. Event and status fields use allowlists. Prompt text, tool arguments, credentials, names, raw provider errors, and model reasoning are excluded. The app does not create persistent log files. Configure retention in the host or container log driver if operational logs are collected.
- **Privacy boundaries.** The demo is intended for synthetic input. Optional LLM mode sends recent chat and tool observations to the selected provider. The session boundary is Streamlit session state, with no account system or server-side database. Tool authorization and data-only observations constrain actions. They do not guarantee resistance to every attempt to influence the model’s wording.

## Optional model providers

```sh
uv sync --locked --extra llm --python 3.11
uv run --no-sync streamlit run streamlit_app.py
```

For optional LLM assistance, copy `.env.example` to `.env` locally or set the same variables in your environment.

| Variable | Meaning |
|---|---|
| `SKYBOT_MODE` | `offline` by default. Set `llm` explicitly to enable a provider. |
| `SKYBOT_PROVIDER` | `gemini` or `openai`. |
| `SKYBOT_MODEL` | A tool-capable model ID available to your account and adapter. |
| `GEMINI_API_KEY` / `OPENAI_API_KEY` | Required only for the selected provider. |

Gemini uses Generate Content and OpenAI uses Chat Completions. Supplying keys alone keeps the default offline. Missing settings or a failed model turn use the local rules. A failure does not switch to another cloud provider. `APP_ENV=test` disables LLM mode regardless of the other settings. Both SDK request and tool-response paths were checked with deterministic stubs. Live authentication, current model access, billing, and response quality are unverified. The historical `gemini-2.5-flash` and `gpt-4o-mini` configurations are recorded in the project lineage, with no hard-coded runtime model.

### Historical travel adapter

The earlier Amadeus Self-Service adapter authenticated to the test environment and queried Flight Offers Search for nonstop USD offers. Its parser normalized the first itinerary and segment and fell back to static fixtures on SDK errors. That Self-Service integration is historical. The code remains in the original private Git history. The active `FlightSearch` contract has only the synthetic implementation. SkyBot has no external flight inventory integration. [Amadeus developer portal](https://admin.developers.amadeus.com/enterprise/enterprise-catalog)

## Containers

```sh
docker compose up --build
```

Open **http://localhost:8501**. Compose binds to localhost and does not read an application env file or mount runtime data. The image includes the offline dependencies, runs as a non-root user, and probes Streamlit’s local health endpoint. A fresh build downloads the base images and locked packages. Use native Python for optional LLM mode.

## Testing and deterministic evaluation

```sh
uv sync --locked --extra llm --python 3.11
uv pip check
uv run --no-sync ruff check .
uv run --no-sync ruff format --check .
uv run --no-sync pytest -q
```

The suite covers the session and tool contracts, both native SDK adapters at their transport boundary, scripted agent scenarios, and the real Streamlit entry point via AppTest. Tests disable provider mode by default and guard outbound TCP connections and DNS resolution. Provider-specific tests use SDK stubs. These checks measure software behavior under specified inputs. They provide no live-model quality or production reliability metrics.

The reviewed baseline passed all 63 tests on Python 3.11.14, including the offline Streamlit booking workflow, session isolation, and reset. The non-root Docker image passed its health and booking smoke tests with external networking disabled.

## Lineage and attribution

SkyBot consolidates sequential Qwasar training projects developed by Khagendra Adhikari, with coursework review milestones in the original history. The owner authorized the consolidation and confirmed portfolio sharing permission. The current code and documentation were refined with AI assistance.

| Original project | Contribution to this consolidation |
|---|---|
| Travel Agent | Streamlit interaction, keyless flight workflow, native Gemini and OpenAI integration pattern |
| Super Travel Agent Part One | Three-store routing and preference tools |
| Super Travel Agent Part Two | Conversation, preference and route-pattern design |
| Super Not Super Travel Agent Part Three | Main implementation baseline, bounded loops and structured debug events |
| Orchestrating Travel | Design submission informing the updated architecture diagram |

The demo is independent of the school, carriers, and providers.

## License and distribution

The [MIT License](LICENSE) applies to SkyBot's original software and documentation that Khagendra Adhikari has the rights to license. Third-party software, libraries, SDKs, and other materials remain subject to their respective licenses and notices. Dependency sources are recorded in `uv.lock`.

This repository distributes source code and dependency specifications. The Docker configuration and instructions are for local builds. The distribution excludes bundled dependencies and prebuilt container images. Anyone distributing an image or dependency bundle in the future must comply with the applicable upstream licenses and notice requirements.

## Limitations and extensions

The fixed inventory covers a small set of US airports. The offline parser handles documented requests and simple route/date follow-ups. Stored preferences can be recalled and discussed. They do not filter or rank the fixture inventory. The app uses temporary session state and does not support real bookings or deployment as a multi-user travel service. Possible extensions include a broader synthetic scenario set, provider contract tests against a separately authorized sandbox, or authenticated storage with explicit retention controls.
