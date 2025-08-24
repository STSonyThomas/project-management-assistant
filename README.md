# SDLCApp – Discord Agent with Clarification-Aware Planning (Portia + Gemini)

An experimental Discord bot that combines:

* **Portia** (planning + tool orchestration + human clarification loops)
* **Google Gemini 2.5 Flash** (LLM + conversation summarization for clarification responses)
* **Custom GitHub tools** (list issues / PRs, create & assign issues, etc.)
* **MongoDB** (persistent storage of plan run state across clarification threads)

The bot listens for mentions in a Discord channel, generates a multi‑step execution plan via Portia, invokes tools, and—when missing required info—spawns a thread to gather structured clarifications from the user before resuming execution.

---

## ✨ Key Features

| Capability | Description |
|------------|-------------|
| Planning & Execution | Uses Portia to produce and execute an agent plan with tool calls. |
| Human-in-the-loop Clarifications | When Portia emits `NEED_CLARIFICATION`, a Discord thread is created; user responses feed back into the plan via `aresume()`. |
| Clarification Summarization | Gemini model summarizes recent thread messages, extracting explicit Q&A answers when possible (structured JSON). |
| GitHub Automation | Tools to list issues, list pull requests, create issues, assign issues; supports label filters & pagination. |
| Multiple Choice Guidance | GitHub repo ambiguity triggers a `MultipleChoiceClarification` for the user to pick the correct repository. |
| Persistent State | Plan run JSON stored in MongoDB to recover context during threaded clarifications. |
| Modular Tooling | Tools live in `tools/` (easily extensible). |
| Test Harness | Basic pytest tests under `test/` (extend as you add tools / behaviors). |

---

## 🧠 High-Level Architecture

```
 ┌───────────────────────────────────────────────────────────────────┐
 |                         Discord Guild                             |
 |  (channel) @bot mention                                           |
 └───────────────┬───────────────────────────────────────────────────┘
		 | user prompt
		 v
	  main.run_agent()  (Portia orchestrator)
		 |
	┌────────┴────────┐
	|  Plan & Execute  |  Portia (planning_model + default_model)
	└───────┬──────────┘
		| tool calls / LLM
	┌───────▼────────────────────────┐
	|   GitHub Tools / Other Tools   |  (HTTP to GitHub API)
	└────────────────────────────────┘
		|
      Clarification needed? ── yes ──► Create Discord thread
		| no                      |  gather user replies
		v                         |  summarize (Gemini)
	   Final Output <──── resume ◄────┘
		|
	  Discord message

 MongoDB: stores serialized Portia PlanRun state per thread (retrieved on resume)
```

---

## 🗂 Repository Structure

```
main.py                # Portia configuration + run_agent entry
server.py              # Discord bot event loop & clarification thread handling
tools/                 # GitHub related tool implementations
utils/helper_agents.py # Gemini-based conversation summarizer
utils/db.py            # MongoDB state helpers
test/                  # Pytest-based tests & stored sample plan outputs
pyproject.toml         # Project metadata & dependencies
uv.lock                # uv lockfile (deterministic dependency resolution)
```

---

## 🔑 Environment Variables (.env)

Create a `.env` file in the project root (never commit secrets):

```env
DISCORD_BOT_TOKEN=xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
GOOGLE_API_KEY=AIza... (Gemini API key)
MONGO_URI=mongodb+srv://user:pass@cluster.mongodb.net/?retryWrites=true&w=majority
GITHUB_TOKEN=ghp_...        # Optional; needed for private repos / higher rate limits
```

Minimum required: `DISCORD_BOT_TOKEN`, `GOOGLE_API_KEY`, `MONGO_URI`.

---

## 🛠 Tech Stack

* Python 3.12+
* [Portia SDK Python](https://pypi.org/project/portia-sdk-python/)
* Discord.py ≥ 2.6
* Google Generative AI (Gemini 2.5 Flash)
* MongoDB (Atlas or self-hosted)
* uv (optional, fast Python package manager) or pip

---

## 🚀 Getting Started

### 1. Clone & Enter
```powershell
git clone <your-fork-url> sdlcApp
cd sdlcApp
```

### 2. Create & Populate `.env`
See the template above.

### 3. Install Dependencies
Using uv (preferred):
```powershell
uv sync
```

Or with pip + virtualenv:
```powershell
python -m venv .venv
./.venv/Scripts/Activate.ps1
pip install -e .
```

### 4. Run the Bot
```powershell
uv run python server.py
```

If using pip env:
```powershell
python server.py
```

You should see: `✅ Logged in as <botname>`.

---

## 🤖 Usage Flow

1. In any channel where the bot is present, mention it: `@YourBot List open bug issues in org/repo foo/bar labeled security`.
2. Bot constructs a Portia plan and executes tools.
3. If required parameters are missing or ambiguous (e.g., repo not found) Portia requests clarification.
4. Bot opens a thread titled `Clarification: ...` and posts a formatted question / multiple choice list.
5. You reply in the thread. If multiple answers are given over several messages, Gemini summarization attempts to compile them into structured answers.
6. Bot resumes plan execution; repeats clarification if still insufficient.
7. Final answer posted either to the original channel (first interaction) or the clarification thread (resumption path).

---

## 🔄 Clarification Mechanics

Portia may emit any of these clarification types:

* `MultipleChoiceClarification` – Bot prints options as bullet points.
* `ActionClarification` – Provides an action URL or next-step pointer.
* `InputClarification` – Free-form text needed from user.
* `ValueConfirmationClarification` – Asks user to confirm an inferred value.

Thread reply processing pipeline:

1. Fetch last N thread messages (`fetch_thread_window_as_string`).
2. Send window text to Gemini summarizer (`summarize_conversation_with_gemini`).
3. If model returns `mode="qa"` with `list_options`, treat them as ordered clarification answers (list passed into `run_agent`).
4. Otherwise pass summary (or raw message) as a single answer string.
5. Resume Portia with `aresume()`.

---

## 🧪 Testing

Run all tests:
```powershell
uv run pytest -q
```

Add new tests in `test/` naming them `test_*.py`. Favor:
* Tool unit tests (mock HTTP / GitHub)
* Clarification state transitions (serialize / deserialize PlanRun)
* Summarizer fallback behavior

---

## 🧰 Extending Tools

Add a new tool:

1. Implement a function or class in `tools/`.
2. Decorate with `@tool` (Portia) or subclass `Tool` if you need custom clarification logic.
3. Add to `myToolRegistry` (see `tools/__init__.py`).
4. Reference it naturally in user prompts; Portia planner will decide to call it.

Clarification example for ambiguous repo names leverages `_find_repos_partial` to construct `MultipleChoiceClarification`—follow a similar pattern for other disambiguations.

---

## 💾 Persistence Layer

Each active clarification thread maps to a MongoDB document keyed by `(userId, channelId, threadId)`. Stored fields:

```jsonc
{
  "userId": "...",
  "channelId": "...",
  "threadId": "...",
  "content": "<serialized PlanRun JSON>",
  "state": "pending|closed"
}
```

On resume we `json.loads` the content and reconstruct a `PlanRun` via `PlanRun.model_validate()`.

---

## 🔐 Security & Safety Notes

* Never commit `.env` or credentials.
* Validate user input if adding tools that perform mutations (e.g., shell, external APIs).
* GitHub tokens should have least privilege (repo:read, or repo:write only if creating issues is necessary).
* Rate limiting: Unauthenticated GitHub API is low (60 req/hour per IP). Provide `GITHUB_TOKEN` for reliability.
* Consider adding timeouts & retries for external calls.
* Sanitize output posted back to Discord (avoid embedding raw HTML/markdown that could mention other users inadvertently).

---

## 🧭 Roadmap Ideas

* Singleton Portia instance (avoid re-instantiation cost in `run_agent`).
* Better error handling & logging wrappers around `arun/aresume`.
* Session pruning / TTL cleanup job.
* Richer clarification formatting (buttons / selects via Discord interactions).
* Caching layer for GitHub API responses.
* Observability: structured logs + tracing.
* Retry & exponential backoff for network errors.
* Add CI (GitHub Actions) to run tests + lint.
* Add code style (ruff / black) & type checking (mypy / pyright).
* Add Dockerfile for container deployment.

---

## ⚠ Known Limitations / Potential Issues

| Area | Issue | Suggested Mitigation |
|------|-------|----------------------|
| Async entry | `run_agent` is called directly in `__main__` without `asyncio.run()` | Replace with an async main or remove block. |
| Portia instance | Re-created each invocation | Promote to module-level singleton. |
| Type hints | `context: PlanRun` but passed `None` | Change to `Optional[PlanRun]`. |
| Clarification duplication | Two identical `if NEED_CLARIFICATION` blocks | Merge blocks. |
| Final output extraction | Assumes `.summary` exists | Add defensive fallback if missing. |
| Missing error handling | No try/except around LLM/tool errors | Wrap & send user-friendly error message. |
| Thread ownership | Fetch uses current author; different responder breaks retrieval | Key by thread only or store original user in record. |
| Session growth | `SESSIONS` never pruned | Add periodic cleanup by timestamp. |
| Bare `except` | `_typing` swallows all exceptions | Narrow or log. |
| Blocking operations | Network calls inline with Discord loop | Consider background tasks / executors. |

---

## 🧩 Troubleshooting

| Symptom | Possible Cause | Fix |
|---------|----------------|-----|
| Bot not starting | `DISCORD_BOT_TOKEN` missing | Add to `.env` and re-run. |
| Plan never resumes | Mongo not reachable | Verify `MONGO_URI` & network ACLs. |
| GitHub rate limit errors | Missing / invalid `GITHUB_TOKEN` | Provide a PAT with proper scopes. |
| Clarification thread silent | Summarizer exception | Add logging / fallback to raw message. |
| UnicodeEncodeError in Windows console | Default code page | Run `chcp 65001` before launching. |

Enable debug logging (example snippet you can add):
```python
import logging
logging.basicConfig(level=logging.DEBUG)
```

---

## 🧪 Example Interaction (Conceptual)

User: `@Bot list open issues in octocat/Hello-World labeled bug`

Bot: (If missing or ambiguous) `Could not retrieve issues for 'octocat/Hello-World'. Did you mean one of these? ...`

User (thread reply): `octocat/hello-world-fork`

Bot: Lists issues, summarizes, returns a final structured answer.

---

## 🧑‍💻 Development Tips

* Use a separate test Discord server.
* Consider enabling privileged intents only if necessary (Member intent, etc.).
* Keep tool outputs concise—Portia summary can explode with large JSON.
* For large GitHub repos, limit pages (`max_pages=1`) to keep latency low.

Run a quick smoke test (plan run) directly:
```python
# inside a Python REPL with env loaded
from main import run_agent
import asyncio
asyncio.run(run_agent("List open issues in org/repo example", "u", "c", None))
```

---

## 📄 License

Add your license of choice (e.g., MIT) here.

---

## 🙌 Contributing

1. Fork the repo
2. Create a feature branch (`feat/tool-x`)
3. Add / run tests (`uv run pytest`)
4. Submit PR with clear description & screenshots (if UX changes)

---

## 📬 Feedback

Open an issue or start a discussion if you have ideas for improving the clarification loop, additional tools, or deployment patterns.

---

Happy hacking! 🚀

