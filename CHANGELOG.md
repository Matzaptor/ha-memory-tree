# Changelog

Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), versions follow
[Semantic Versioning](https://semver.org/).

## [Unreleased]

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

[Unreleased]: https://github.com/Matzaptor/ha-memory-tree/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/Matzaptor/ha-memory-tree/releases/tag/v0.1.0
