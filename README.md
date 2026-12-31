# Memory Tree

Long-term memory for the Home Assistant conversation agent, one tree per person.

> Remember that I'm allergic to walnuts.
> The plastic bin is collected on Tuesday.
> Forget what I told you about the dentist.

The agent saves lasting facts, files them by topic, corrects them when they change and reads them
when they matter. Each person has a private tree; the household shares others. Who may read what
is enforced in code, not asked of the model.

**Status:** 0.1.1, a test release. Expect rough edges and keep a backup.

## Requirements

- Home Assistant 2026.12.0 or later.
- A conversation agent based on a language model with **Control Home Assistant** enabled (the
  Assist API). Tested with the Anthropic integration and Claude Haiku 5.5; other models have not
  been tried.
- A [person](https://www.home-assistant.io/integrations/person/) linked to a user account, for
  each member of the household who wants private memories.

No add-on, database or extra hardware.

## Installation

With HACS: add this repository as a custom repository of type **Integration**, search for
**Memory Tree**, install and restart Home Assistant. While releases are pre-releases, enable beta
versions for this repository to see it.

By hand: unpack `memory_tree.zip` from the release into `config/custom_components/memory_tree/`
and restart Home Assistant.

Then **Settings > Devices & services > Add integration > Memory Tree**. There is nothing else to
configure: agents that use Assist get the memory from their next conversation.

## How the memory is organised

| Tree | Holds | Path |
|---|---|---|
| One per person | Preferences, health, people and plans of that person | `me` |
| `home` | Facts about this household | `home` |
| `commons` | Knowledge that does not depend on the household | `commons` |
| Added in the panel | Anything else that is shared, such as a holiday house | its name |

Under a tree the agent creates topics, up to 4 levels, each with a description and optional notes
on how to use it. A memory is one sentence of at most 500 characters. It can be pinned (always
present in the conversation, for things such as an allergy) or expire on a date; expired memories
are deleted 30 days later.

## Who is speaking

Home Assistant tells who is signed in, not who is talking.

| Request from | Treated as |
|---|---|
| The app or browser, signed in as a user linked to a person | that person |
| A voice satellite | unknown, unless a [voice recognition](#voice-recognition) integration says otherwise |
| An account or device marked as shared in the options | unknown |
| An automation, or a user without a person | unknown |

| Speaker | Own tree | Other people's | `home` and shared trees | `commons` |
|---|---|---|---|---|
| A person | read, write | only what they shared | read, write | read, write |
| Unknown | none | only what they shared with everyone | set by you, plus what was shared with everyone | set by you |

The agent files what you say about the people who live with you under `home`, where they read it
too. What concerns only you, people who do not live there, and delicate matters such as health or
money go under `me`. That choice is the model's: check the panel.

## Sharing a memory

In the **Memory** panel, edit a memory and choose **Who else can hear it**:

| Choice | Heard by |
|---|---|
| Only me (your tree) or as set in the options (shared trees) | the usual readers |
| Everyone who lives here | every identified person |
| Anyone, also an unrecognised voice | also voice satellites and guests, whatever the options say |

- Sharing opens **reading** that one memory. The others see its topic names, not the topic
  descriptions, notes or other memories.
- Only a signed-in person can share, in the panel. The agent has no way to do it.
- Sharing covers the text you saw: if the agent rewrites the memory, or it moves to another tree,
  sharing ends and you choose again.

A voice satellite cannot tell a family member from a stranger: what **Anyone** hears, a visitor
in the room hears too.

## Options

| Option | Effect |
|---|---|
| When nobody is identified | **Closed** (default): read `commons`, save nothing. **Read**: read the shared trees. **Read and add**: also add to them. |
| Trust recognised voices | Let a voice recognition integration identify speakers. Off by default. |
| Shared accounts | Accounts used by more than one person, such as that of a wall tablet. |
| Shared devices | Devices used by more than one person, whoever is signed in. |

**Mark every shared tablet and browser.** Otherwise whoever uses it speaks as the person signed in.

With **Read and add**, what unknown speakers write is marked unverified, told to the model as
such, never pinned and never placed in the system prompt. They can change only unverified
memories, at most 20 times an hour and up to 200 memories in all.

## The Memory panel

Every user gets a **Memory** entry in the sidebar to browse, add, correct, verify and delete what
they may read, and to export it as JSON. Administrators see one thing more: the trees of people
who were removed, to delete them or give them to a person. Administrators see no other person's
memories there or through the agent.

Removing a person hides their tree at once; nothing is deleted until an administrator says so.
**Removing the integration deletes all memories.** They are part of Home Assistant backups.

## Privacy: what this does not protect

- Separation holds between household members in normal use, not against an administrator or
  anyone who can read the configuration folder or a backup. Nothing is encrypted.
- Whatever the agent reads goes to your model provider, and can appear in the traces and debug
  logs that administrators see.
- The agent refuses to save text that looks like a password, a code, a payment card or a bank
  account. This is a safety net, not a guarantee: do not rely on it.
- What you share is heard by others: once said, it cannot be taken back.
- A memory is information, never an authorisation. Do not use it to decide who may open a door.
- A person removed and created again with the same name while the integration is not loaded
  would get the old memories.

## Voice recognition

Memory Tree does not recognise voices. Another integration can tell it who is speaking, without
depending on it:

```python
providers = hass.data.setdefault("assist_speaker_providers", {})
providers["my_domain"] = provider  # remove it when the integration unloads
```

`provider(hass, llm_context)` is a callback returning `None` when it knows nothing about the
request, or a mapping:

| Key | Meaning |
|---|---|
| `person_id` | Id of the recognised person, or `None` for a voice it does not know |
| `confidence` | From 0 to 1. The provider applies its own threshold before naming anybody |
| `isolated` | `True` only if the history and system prompt of the conversation belong to this speaker alone |

It is asked only for requests from voice satellites, when the conversation starts and at every
tool call, and only if **Trust recognised voices** is on. A recognised person gets the shared
trees; their private tree opens only with `isolated`, because a satellite conversation is
otherwise shared by whoever speaks within a few minutes. A voice can be imitated or recorded.

## Limits of this release

- No memories are extracted from conversations in the background: the agent saves while it talks.
- Search matches words, ignoring case and accents, not meaning.
- A new memory appears in the index of the next conversation; tool results are always current.
- The panel and the setup dialogs are in English and Italian.
- Topics left empty stay until the agent or you delete them.
- Up to 5,000 memories.

## Troubleshooting

To see what the integration does, enable debug logging from its page in **Devices & services**.
The diagnostics download holds counts, never memories. Debug logs of your conversation
integration may contain them.

See [CONTRIBUTING.md](CONTRIBUTING.md) to take part, [SECURITY.md](SECURITY.md) to report a
vulnerability and [docs/design.md](docs/design.md) for the reasoning behind it.

## License

[Apache-2.0](LICENSE).
