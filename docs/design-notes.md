# Design notes

The design is in [design.md](design.md). Set aside while writing it:

- a separate LLM API of our own: an `llm` platform adds the tools to Assist instead;
- SQLite with full-text search: Home Assistant's `Store` is enough at household size;
- the person `id` as owner key, and a personal index in the prompt for voice (see below).

## "Who is speaking" contract

One function answers for every request: `person_id`, `confidence`, `source`
(`account` | `voice` | `unknown`). `voice` will come from the sibling project `ha-voice-id`
(own code, requirements stage). The rules are in [design.md](design.md#who-is-speaking).

- `LLMContext.context.user_id` gives the Home Assistant user; the person with that `user_id`
  attribute is the speaker. The websocket commands of the Assist pipeline and of conversation
  set it from the connection (`connection.context(msg)`).
- A chat session belongs to the user who started it: another user gets `Unauthorized`
  (`helpers/chat_session.py`). Satellite sessions have no user.
- An account identifies the device's login, not who is talking: a wall tablet or a shared browser
  logged in as one user is that user.
- A person can exist without an account and without trackers.
- The person's `id` is **not** a safe owner key on its own: it is the slugified name, made unique
  only among persons that exist now (`helpers/collection.py`, `IDManager.generate_id`). Delete a
  person and create one with the same name, and the new one gets the same `id`. Read from the
  source, not tried.

## Home Assistant facts

Checked against Home Assistant core 2026.12.4 (`helpers/llm.py`) on 2026-12-31:

- `llm.async_register_api(hass, api)` registers an `API`; its `async_get_api_instance` receives
  an `LLMContext` with `platform`, `context`, `language`, `assistant`, `device_id`, `agent_id`.
- `API.requires_admin` defaults to `False`; keep it so, every household member uses the agent.
- The Anthropic conversation agent accepts several LLM APIs at once.
- Developer docs: https://developers.home-assistant.io/docs/core/llm/

Also checked in the same version:

- `assist_satellite` starts every satellite pipeline with a bare `Context()`: no `user_id`.
  Open core proposal to attach one (wake word or voice mapped to a user):
  [architecture#1513](https://github.com/home-assistant/architecture/discussions/1513). If it
  lands, a `user_id` on a satellite is no longer a signed-in user.
- A satellite keeps its `conversation_id` until the chat session expires (5 minutes idle), so
  one history can span several speakers.
- **System prompt and tools are frozen for a conversation** (`chat_log.py`,
  `async_provide_llm_data`). They are rebuilt only when agent, `user_id`, `device_id`, API ids
  or `extra_system_prompt` change. Only `llm_context` is refreshed on each turn. So:
  - permissions must be checked inside each tool call, never only when the tool list is built;
  - the index in the prompt does not reflect writes made later in the same conversation;
  - a speaker recognised by voice who changes mid-conversation would still see the first
    speaker's index in the prompt. Nothing per-person can rely on the prompt alone for `voice`.
  - delivering per-person memories as tool results avoids the rebuild, but the results stay in
    the history: the next speaker of the same conversation is still answered by a model that sees
    them. Unsolved for `voice` (options: new conversation on speaker change, or no private
    memories by voice).
  - The sibling project reports both effects (prompt of the first speaker, their tool results in
    the history) reproduced on 2026.12.4 in a container, with real pipeline and chat log and a
    fake model. A wrapper agent with one conversation per speaker kept them apart there.
- Integrations can add tools and a prompt fragment to the built-in Assist API with an `llm`
  platform: `async_get_tools(hass, llm_context, api_id) -> LLMTools | None`
  (`components/llm/__init__.py`). Tool names must start with `<domain>__`. This is an
  alternative to registering a separate API: nothing to select in the agent. The Assist API is
  also reachable from the MCP server and AI tasks, so filter on the context.

## Anthropic facts

From the platform docs on 2026-12-31:

- Models with preserved thinking (Haiku 5.5 among them) check that `system`, `tools` and earlier
  messages are unchanged; on Haiku 5.5 a mismatch is a *possible* 400 error.
  [Prefix checks](https://platform.claude.com/docs/en/build-with-claude/preserved-thinking/prefix-checks).
  Home Assistant keeps them static (see above) except when the rebuild conditions change.
- Minimum cacheable prompt: 512 tokens on Haiku 5.5, 4096 on Haiku 4.5.

## Other constraints

- The reference agent is a small model (Claude Haiku 5.5, `assist` API, prompt caching on): tool
  descriptions must be unambiguous and the quality of spontaneous writes must be tested with it.
- Not measured yet: latency added by a tool round trip on a voice request.
