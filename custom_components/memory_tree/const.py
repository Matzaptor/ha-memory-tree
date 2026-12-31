"""Constants of the Memory Tree integration."""

from enum import StrEnum
from typing import Final

DOMAIN: Final = "memory_tree"

CONF_UNKNOWN_ACCESS: Final = "unknown_access"
CONF_TRUST_VOICE: Final = "trust_voice"
CONF_SHARED_USERS: Final = "shared_users"
CONF_SHARED_DEVICES: Final = "shared_devices"


class UnknownAccess(StrEnum):
    """What a speaker nobody has identified may do with the shared memories."""

    CLOSED = "closed"
    READ = "read"
    READ_ADD = "read_add"


# Key in hass.data where other integrations register who is speaking, by domain.
# A provider is a callback ``(hass, llm_context) -> dict | None``: see identity.py.
SPEAKER_PROVIDERS: Final = "assist_speaker_providers"

OWNER_HOME: Final = "home"
OWNER_COMMONS: Final = "commons"
# Path alias of the speaker's own memories
OWN_ROOT: Final = "me"

MAX_DEPTH: Final = 4
MAX_TEXT: Final = 500
MAX_NAME: Final = 60
MAX_DESCRIPTION: Final = 200
MAX_NOTES: Final = 1000
MAX_MEMORIES: Final = 5000
MAX_BRANCHES: Final = 1000
MAX_SHARED_OWNERS: Final = 30
MAX_UNVERIFIED: Final = 200
UNVERIFIED_WRITES_PER_HOUR: Final = 20
# Expired memories are kept this long, so that a wrong date can be corrected
EXPIRED_KEPT_DAYS: Final = 30

# Characters of index and pinned memories placed in the system prompt
INDEX_BUDGET: Final = 2000
SEARCH_LIMIT: Final = 20
BROWSE_LIMIT: Final = 100
