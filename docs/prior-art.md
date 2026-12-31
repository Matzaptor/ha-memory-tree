# Prior art

The owner's rule: if a project already exists and is well maintained, use it and contribute;
otherwise build one. Checked on **2026-12-31** from GitHub data and README pages; nothing was
installed or tried. Check again before starting.

| Project | State on that day | Why it does not fit |
|---|---|---|
| [goruck/home-generative-agent](https://github.com/goruck/home-generative-agent) | 394 stars, very active | A complete agent of its own; needs PostgreSQL with pgvector. Has per-person memory |
| [hoornet/home-mind](https://github.com/hoornet/home-mind) | 102 stars, very active, AGPL | Its own conversation agent; all voice satellites share one memory |
| [jayzuccarelli/ha-memory](https://github.com/jayzuccarelli/ha-memory) | 14 stars, one author, quiet since 2026-11-20 | Flat markdown files, five fixed types, no speaker identity |
| [peddamat/ha-memory](https://github.com/peddamat/ha-memory) | fork of the above, no stars | Same model |
| [tonymorello/ha-assist-memory](https://github.com/tonymorello/ha-assist-memory) | 1 star, three weeks old, active | Banks per agent, not per person; no tree |
| [Riscue/ha-ai-memory](https://github.com/Riscue/ha-ai-memory) | 18 stars, one author, quiet since 2026-11-11 | SQLite with embeddings, two levels, "private" means per agent, not per speaker |

Found in a second search the same day (README and repository metadata only):

| Project | State on that day | Fit |
|---|---|---|
| [bzumik1/ha-assistant-memory](https://github.com/bzumik1/ha-assistant-memory) | Apache-2.0, 9 days old, one author, 131 commits, tests and model evals, release 0.2.1 | The closest one. Flat facts plus command and conversation history, **one memory shared by everyone**, no tree. Adds tools to the Assist API |

Worth reading there: refusing secrets in code, requiring the user's own words before saving a
fact, to-do and calendar entities as the review interface, an eval harness on a fake home.

Home Assistant itself: no memory feature found in the roadmap.
[roadmap#159](https://github.com/OpenHomeFoundation/roadmap/issues/159) is about conversation
history and lists memory as out of scope.

**Decided on 2026-12-31: build our own.** Not chosen:

- Home Generative Agent: replaces the current agent and needs PostgreSQL.
- `ha-assistant-memory`, as is or by proposing changes upstream: one shared memory is its stated
  design, so owners and a tree would change its data model; too young to call well maintained.

Worth reading for ideas: the tool set and size limits of `ha-assist-memory`, the auto-created
branches of `ha-ai-memory`, the refusal to store codes and passwords in `home-mind`.
