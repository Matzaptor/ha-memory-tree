# Requirements

## Wanted

- Memories organised in levels: owner (person, home, commons), then main topic, then secondary
  topic, possibly down to N levels.
- Every branch has a description and notes.
- The first level is not a fixed list: it may differ from user to user.
- The agent manages branches and leaves by itself.
- The agent reads and updates memories often, both when asked and on its own initiative.
- Only the memories that are needed are loaded, never all of them at once.
- Per-person memories apply when the agent can tell who is speaking. From a companion app it
  can (the device and its account identify the person); from a voice satellite today it cannot.
  `unknown` is a person nobody has identified.
- A vector database is welcome if it helps, simpler solutions too. Effort is not a concern; the
  limit is the hardware.

## Decided by the owner

- 2026-12-31: build our own project. Using or contributing to an existing one, including
  proposing per-person memory upstream first, was set aside (see [prior-art.md](prior-art.md)).

Decided on the owner's delegation on 2026-12-31, revisable (see [design.md](design.md)):

- `unknown`: the installer chooses; closed by default (read `commons`, write nothing).
- Nobody reads another person's memories. Every identified person reads and edits `home`.
- Review by voice and in a dedicated panel, with JSON export.
- A removed person's memories are detached and hidden, never purged automatically.
- Secrets are refused.
- No background extraction in the first version.
- Shared devices and users can be marked, and count as `unknown`.
- Repository private until the owner decides to publish it, under Apache-2.0.
- Nothing beyond the Home Assistant host.
- 2026-12-31: being a home, certain facts must be shareable, as an option and safely; secrets
  never. Answered with per-memory sharing chosen in the panel.
