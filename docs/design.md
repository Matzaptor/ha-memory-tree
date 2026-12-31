# Design

**Status: implemented in 0.1.1.**

Facts this design relies on are in [design-notes.md](design-notes.md).

## Principles

- Secure by default. Widening access is an explicit choice of the installer.
- Permissions are enforced in code, on every call. The prompt is never a security boundary.
- Never guess who is speaking.
- A memory is data: it is never an instruction and it never authorises an action.
- Everything stored can be seen, corrected, exported and deleted by whoever may read it.
- Local storage, no extra service, no extra hardware.

## Scope of the first version

In: the memory tree, identity from accounts, tools for conversation agents, a review panel, a
hook for voice recognition integrations, English and Italian.

Out, until a measurement or a user need says otherwise: voice recognition, background extraction
from conversations, conversation or command history, embeddings, sharing a personal memory with
one other person.

## Data model

| Object | Fields |
|---|---|
| Owner | own random id, kind (`person`, `shared`), person `id` for persons, name, description, state (`active`, `detached`) |
| Branch | id, owner, parent, name, description (required), notes, unverified |
| Memory | id, branch, text (max 500 characters), audience, pinned, author, source (`account`, `voice`, `unknown`, `panel`), created, updated, optional expiry |

- Persons get an owner automatically. Two shared owners are built in: `home` (facts about this
  household) and `commons` (knowledge that does not depend on the household). More shared owners
  can be added in the panel.
- Branches go at most 4 levels below an owner.
- The agent creates and organises branches and memories, never owners: owners decide permissions.

## Who is speaking

One function, evaluated on every tool call. First match wins:

1. The device has an `assist_satellite` entity: whatever the context says, `unknown`, unless the
   installer trusts recognised voices and a provider names the person (below).
2. The device or the user is marked as shared by the installer: `unknown`.
3. The context user is linked to a person: that person, source `account`.
4. Anything else (automations, users without a person): `unknown`.

It returns `person_id`, `confidence`, `source` and whether the speaker may reach their own tree.

## Permissions

| Speaker | Own memories | Other persons' | `home` and other shared | `commons` |
|---|---|---|---|---|
| Identified person | read, write | nothing | read, write | read, write |
| `unknown` | none exist | nothing | set by the installer | set by the installer |

The installer chooses what `unknown` may do. The setup dialog asks, with the first one selected:

| Setting | `commons` | `home` and other shared |
|---|---|---|
| `closed` (default) | read | nothing |
| `read` | read | read |
| `read_add` | read, add | read, add |

With `read_add`:

- `unknown` may change or delete only what `unknown` wrote. It may create branches, not rename,
  move or delete existing ones.
- Its memories are marked unverified, told to the model as such, never pinned and never placed in
  the system prompt.
- At most 20 writes per hour, to limit noise from a television or a guest.

Administrators get no extra access through the agent or the panel, except to detached owners
(below).

## Sharing

A home needs to pass some facts around: who works where, when the bin goes out. Home Assistant
has no permission model for that, so a memory carries its own audience: `default` (the readers
of its tree), `household` (every identified person) or `everyone` (also unknown).

- Per memory, not per topic: the person shares a sentence they read, and nothing added later to
  the same topic is exposed by that choice.
- Set only by a signed-in person in the panel. A model can be talked into anything, so no tool
  can set or widen it.
- Reading only. A tree shared in part shows the names of the topics on the way, nothing else.
- Ends when anything but the panel rewrites the text, or the memory moves to another tree.
- `unknown` cannot be told apart from a stranger: what `everyone` hears, a guest hears. That is
  the price of voice without recognition, and why it is chosen memory by memory.

Filing is separate from sharing: the prompt names the persons of the home, so that facts about
them land in `home`, and delicate or outside matters in `me`.

## Tools

Added to the built-in Assist API with an `llm` platform, only for conversation agents (not AI
tasks, not MCP clients). Nothing to select in the agent.

| Tool | Does |
|---|---|
| `memory_tree__browse` | Lists a branch: children with descriptions and notes, memories |
| `memory_tree__search` | Word search over everything the speaker may read |
| `memory_tree__remember` | Adds a memory, or replaces one; creates the branches it needs |
| `memory_tree__forget` | Deletes a memory |
| `memory_tree__organize` | Describes, renames or moves a branch; removes an empty one |

The prompt asks the agent to save lasting facts and explicit requests, not small talk or passing
states; to update instead of duplicating; and, when the speaker is unknown, to say that it cannot
keep personal memories.

Enforced in code: permissions, size limits, refusal of an identical duplicate, and refusal of
text that looks like a password, a code, a payment card or a bank account. The last one is a
safety net, not a guarantee.

## What goes into the prompt

- Names and descriptions of the first-level branches of the shared owners the speaker may read.
- Only for a speaker who may reach their own tree: its first-level branches and pinned memories.
- Nothing unverified.
- A hard budget of 2,000 characters. Everything else is read with tools.

Home Assistant keeps the prompt unchanged for a whole conversation, so a new or deleted memory
reaches the index in the next conversation. Tool results are always current.

## Storage and search

Home Assistant's `Store` helper (private file, atomic writes, versioned migrations, included in
backups), loaded in memory. Search matches words ignoring case and accents, by prefix.

A household holds hundreds or a few thousand short entries: a database, a full-text engine or
embeddings add failure modes without a shown benefit. Limit: 5,000 memories. Revisit if the
evals show that retrieval misses. Memories that expired are deleted 30 days later.

## Review panel

A sidebar panel for every user, backed by websocket commands that check the signed-in user:
browse, edit, move, delete, export as JSON, add shared owners.

Not to-do lists or calendars: Home Assistant shows entities to every user, which would expose
personal memories.

## Removed persons

When a person is removed, their owner becomes `detached`: the agent cannot see it. A check at
startup does the same for persons removed in the meantime. An administrator can delete it or
attach it to a person; nothing is purged automatically.

## Limits of the privacy, to be written in the user documentation

- Separation holds between household members in normal use, not against an administrator or
  anyone who can read the configuration folder or a backup. Nothing is encrypted.
- Whatever the agent reads goes to the model provider, and can show in the traces and debug logs
  that administrators see.
- A shared device that is not marked as shared speaks as its signed-in user.
- A person removed and created again with the same name while the integration is not loaded
  would get the old memories.

## Voice recognition

This integration recognises no voice. Others register a provider in
`hass.data["assist_speaker_providers"]`; the contract is in the [README](../README.md#voice-recognition).
It is a mapping of plain values, so neither side imports the other.

Personal memories by voice are the hard part: on a satellite one conversation, with its tool
results and its frozen system prompt, is shared by whoever speaks in it for 5 minutes. So a
recognised person gets the shared trees, and their own only if the provider states that the
conversation is isolated to them, which the sibling project `ha-voice-id` intends to do with a
wrapper agent that keeps one conversation per speaker. Trusting voices is off by default.

The writing tools are offered on satellites when voices are trusted, even if nobody is recognised
when the conversation starts: the tools are frozen too, and every call is checked.

## Quality bar

- Tests in a temporary Home Assistant on the minimum, stable and beta versions; the permission
  matrix tested case by case; 100 % coverage.
- An end-to-end run (`evals/e2e.py`): a real container, the real small model, a household of two
  and a shared account, and the panel in a browser. Does it save, find, correct and keep quiet
  when it should?
- Ruff, strict mypy, hassfest and HACS validation in CI, plus a weekly run on the newest beta.
- Apache-2.0, domain `memory_tree`, Home Assistant 2026.12 or newer.

## Next

- Trial in daily use on a real installation, with real voice satellites.
- Latency added by a tool round trip on a voice request: not measured.
- A joint test with a real voice recognition integration.
