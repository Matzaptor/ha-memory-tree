# Changelog

Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), versions follow
[Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.1.1] - 2026-12-31

### Added

- Sharing of single memories, chosen in the panel by a signed-in person: with everyone who lives
  in the home, or with anyone, an unrecognised voice included. Nothing is shared by default.

### Fixed

- What was said about another person of the home could be filed privately, out of their reach.
  The model is now told who lives there and what belongs in `home`.

Going back to 0.1.0 is only possible while nothing is shared.

## [0.1.0] - 2026-12-31

First test release.

### Added

- Long-term memory for conversation agents that use the Assist API: tools to browse, search,
  remember, forget and organise, and a short index in the system prompt.
- A tree per person, `home`, `commons` and further shared trees, with topics up to 4 levels.
- Permissions checked on every call; personal trees closed to voice satellites, automations and
  accounts or devices marked as shared.
- Refusal to store text that looks like a password, a code, a payment card or a bank account.
- A Memory panel to review, correct, verify, export and delete; trees of removed people handled
  by an administrator.
- A hook for voice recognition integrations.
- English and Italian.

[Unreleased]: https://github.com/Matzaptor/ha-memory-tree/compare/v0.1.1...HEAD
[0.1.1]: https://github.com/Matzaptor/ha-memory-tree/compare/v0.1.0...v0.1.1
[0.1.0]: https://github.com/Matzaptor/ha-memory-tree/releases/tag/v0.1.0
