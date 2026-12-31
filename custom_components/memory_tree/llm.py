"""Tools that let a conversation agent use the memory, added to the Assist API."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any, override

import probatio

from homeassistant.components.llm import LLMTools
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.llm import (
    LLM_API_ASSIST,
    LLMContext,
    Tool,
    ToolAnnotations,
    ToolInput,
    ToolResult,
)

from .const import BROWSE_LIMIT, DOMAIN
from .errors import MemoryTreeError
from .identity import async_is_satellite, async_persons, async_resolve_speaker
from .models import Audience, Branch, Memory, Owner
from .permissions import Speaker, can_add
from .prompt import build_prompt

if TYPE_CHECKING:
    from .manager import Manager

_CONVERSATION = "conversation"

_READ = ToolAnnotations(
    read_only=True, destructive=False, idempotent=True, open_world=False
)
_WRITE = ToolAnnotations(destructive=False, open_world=False)
_DELETE = ToolAnnotations(open_world=False)


def _memory(memory: Memory) -> dict[str, Any]:
    data: dict[str, Any] = {"id": memory.id, "text": memory.text}
    if memory.unverified:
        data["unverified"] = True
    if memory.pinned:
        data["pinned"] = True
    if memory.expires:
        data["expires"] = memory.expires
    if memory.audience is not Audience.DEFAULT:
        data["shared_with"] = memory.audience.value
    return data


def _topic(manager: Manager, speaker: Speaker, branch: Branch) -> dict[str, Any]:
    data: dict[str, Any] = {
        "path": manager.path(branch, speaker),
        "memories": len(manager.readable_memories(speaker, branch.id)),
    }
    if manager.reads_all(speaker, manager.owners[branch.owner_id]):
        data["description"] = branch.description
    if branch.unverified:
        data["unverified"] = True
    return data


def _tree(manager: Manager, speaker: Speaker, owner: Owner) -> dict[str, Any]:
    data: dict[str, Any] = {
        "path": manager.key_of(owner, speaker),
        "topics": [
            _topic(manager, speaker, b)
            for b in manager.readable_children(speaker, owner, None)
        ],
    }
    if manager.reads_all(speaker, owner):
        data["description"] = owner.description
    else:
        data["read_only"] = True
    return data


def _browse(manager: Manager, speaker: Speaker, args: dict[str, Any]) -> dict[str, Any]:
    if not args.get("path", "").strip("/ "):
        return {"trees": [_tree(manager, speaker, o) for o in manager.roots(speaker)]}
    owner, branch = manager.resolve(speaker, args["path"])
    if branch is None:
        return _tree(manager, speaker, owner)
    memories = manager.readable_memories(speaker, branch.id)
    result: dict[str, Any] = {
        "path": manager.path(branch, speaker),
        "topics": [
            _topic(manager, speaker, b)
            for b in manager.readable_children(speaker, owner, branch.id)
        ],
        "memories": [_memory(m) for m in memories[-BROWSE_LIMIT:]],
    }
    if manager.reads_all(speaker, owner):
        result["description"] = branch.description
        if branch.notes:
            result["notes"] = branch.notes
    if len(memories) > BROWSE_LIMIT:
        result["older_memories_not_listed"] = len(memories) - BROWSE_LIMIT
    return result


def _search(manager: Manager, speaker: Speaker, args: dict[str, Any]) -> dict[str, Any]:
    found = manager.search(speaker, args["query"], args.get("path") or None)
    if not found:
        return {
            "results": [],
            "hint": "No word matched. Browse the likely topics before saying you "
            "do not know.",
        }
    return {
        "results": [
            {
                **_memory(m),
                "path": manager.path(manager.branches[m.branch_id], speaker),
            }
            for m in found
        ]
    }


def _remember(
    manager: Manager, speaker: Speaker, args: dict[str, Any]
) -> dict[str, Any]:
    replaced = manager.memories.get(args.get("replaces") or "")
    shared = replaced is not None and replaced.audience is not Audience.DEFAULT
    memory = manager.remember(
        speaker,
        args["path"],
        args["text"],
        replaces=args.get("replaces") or None,
        description=args.get("description") or None,
        pinned=args.get("pinned"),
        expires=args.get("expires") or None,
    )
    result: dict[str, Any] = {
        "saved": memory.id,
        "path": manager.path(manager.branches[memory.branch_id], speaker),
    }
    if shared and memory.audience is Audience.DEFAULT:
        result["sharing_ended"] = (
            "The old text was shared, the new one is not. Tell the user they can "
            "share it again in the Memory panel."
        )
    return result


def _forget(manager: Manager, speaker: Speaker, args: dict[str, Any]) -> dict[str, Any]:
    memory = manager.forget(speaker, args["id"].strip("[] "))
    return {"forgotten": memory.id, "text": memory.text}


def _organize(
    manager: Manager, speaker: Speaker, args: dict[str, Any]
) -> dict[str, Any]:
    branch = manager.organize(
        speaker,
        args["path"],
        name=args.get("name") or None,
        description=args.get("description") or None,
        notes=args.get("notes"),
        move_to=args.get("move_to") or None,
        delete=args.get("delete", False),
    )
    if branch is None:
        return {"deleted": args["path"]}
    return {
        "path": manager.path(branch, speaker),
        "description": branch.description,
    }


class MemoryTool(Tool):
    """A tool that answers with its errors, so that the model can correct them."""

    integration = DOMAIN

    def __init__(
        self,
        name: str,
        title: str,
        description: str,
        parameters: probatio.Schema,
        run: Callable[[Manager, Speaker, dict[str, Any]], dict[str, Any]],
        annotations: ToolAnnotations,
    ) -> None:
        """Initialize the tool."""
        self.name = f"{DOMAIN}__{name}"
        self.title = title
        self.description = description
        self.parameters = parameters
        self.annotations = annotations
        self._run = run

    @override
    async def async_call(
        self, hass: HomeAssistant, tool_input: ToolInput, llm_context: LLMContext
    ) -> ToolResult:
        """Run the tool for whoever is speaking now."""
        entries = hass.config_entries.async_loaded_entries(DOMAIN)
        if not entries:
            return ToolResult(data={"error": "The memory is not loaded."}, error=True)
        manager: Manager = entries[0].runtime_data
        try:
            args = self.parameters(tool_input.tool_args)
            speaker = async_resolve_speaker(hass, manager.settings, llm_context)
            _ensure_own_tree(hass, manager, speaker)
            return ToolResult(data=self._run(manager, speaker, args))
        except probatio.Invalid as err:
            return ToolResult(data={"error": f"Wrong arguments: {err}"}, error=True)
        except MemoryTreeError as err:
            return ToolResult(data={"error": str(err)}, error=True)


_PATH = "A tree or a topic, such as home/waste or me/food"

_BROWSE_TOOL = MemoryTool(
    "browse",
    "Browse memory",
    "List a tree or a topic of the long-term memory: its subtopics, notes and "
    "memories. Without path it lists the trees you can use.",
    probatio.Schema({probatio.Optional("path", description=_PATH): str}),
    _browse,
    _READ,
)
_SEARCH_TOOL = MemoryTool(
    "search",
    "Search memory",
    "Find memories by words. Use it when you do not know in which topic something is.",
    probatio.Schema(
        {
            probatio.Required(
                "query", description="Words to look for, in the user's language"
            ): str,
            probatio.Optional("path", description=_PATH): str,
        }
    ),
    _search,
    _READ,
)
_REMEMBER_TOOL = MemoryTool(
    "remember",
    "Remember",
    "Save one fact in the long-term memory, or rewrite one with 'replaces'. Missing "
    "topics of the path are created.",
    probatio.Schema(
        {
            probatio.Required(
                "path",
                description="Topic it belongs to, such as home/waste or "
                "me/food/drinks. Reuse existing topics.",
            ): str,
            probatio.Required(
                "text", description="The fact, one sentence that stands on its own"
            ): str,
            probatio.Optional(
                "replaces", description="Id of the memory that this one corrects"
            ): str,
            probatio.Optional(
                "description",
                description="Needed when the path makes a new topic: what goes in it",
            ): str,
            probatio.Optional(
                "pinned",
                description="true only for what matters in every conversation, such "
                "as an allergy",
            ): bool,
            probatio.Optional(
                "expires",
                description="YYYY-MM-DD, last day it is true. Only for temporary facts.",
            ): str,
        }
    ),
    _remember,
    _WRITE,
)
_FORGET_TOOL = MemoryTool(
    "forget",
    "Forget",
    "Delete a memory for good. Use its id, from search or browse. Only when the user "
    "asks or the fact is no longer true.",
    probatio.Schema({probatio.Required("id", description="Id of the memory"): str}),
    _forget,
    _DELETE,
)
_ORGANIZE_TOOL = MemoryTool(
    "organize",
    "Organize memory",
    "Keep the memory tidy: create a topic, change its description or notes, rename "
    "it, move it, or delete it when empty.",
    probatio.Schema(
        {
            probatio.Required(
                "path", description="The topic, such as home/garden"
            ): str,
            probatio.Optional("description", description="What goes in it"): str,
            probatio.Optional(
                "notes", description="How to use this topic; replaces the old notes"
            ): str,
            probatio.Optional("name", description="New name"): str,
            probatio.Optional(
                "move_to", description="Tree or topic to move it under"
            ): str,
            probatio.Optional("delete", description="Delete the empty topic"): bool,
        }
    ),
    _organize,
    _DELETE,
)

_READ_TOOLS: tuple[Tool, ...] = (_BROWSE_TOOL, _SEARCH_TOOL)
_ALL_TOOLS: tuple[Tool, ...] = (
    *_READ_TOOLS,
    _REMEMBER_TOOL,
    _FORGET_TOOL,
    _ORGANIZE_TOOL,
)


@callback
def _ensure_own_tree(hass: HomeAssistant, manager: Manager, speaker: Speaker) -> None:
    if speaker.personal and speaker.person_id is not None:
        manager.ensure_person_owner(
            speaker.person_id, async_persons(hass).get(speaker.person_id, "")
        )


@callback
def async_get_tools(
    hass: HomeAssistant, llm_context: LLMContext, api_id: str
) -> LLMTools | None:
    """Return the memory tools for conversation agents.

    AI tasks and MCP clients get nothing: nobody is speaking to them.
    """
    if (
        api_id != LLM_API_ASSIST
        or llm_context.assistant != _CONVERSATION
        or llm_context.agent_id is None
        or not (entries := hass.config_entries.async_loaded_entries(DOMAIN))
    ):
        return None
    manager: Manager = entries[0].runtime_data
    speaker = async_resolve_speaker(hass, manager.settings, llm_context)
    _ensure_own_tree(hass, manager, speaker)
    # The tools stay the same for a whole conversation, and on a satellite a later
    # sentence can be recognised: offer the writing tools there, and check each call
    voice = manager.settings.trust_voice and async_is_satellite(
        hass, llm_context.device_id
    )
    writable = voice or any(
        can_add(speaker, owner, manager.settings.unknown_access)
        for owner in manager.roots(speaker)
    )
    persons = async_persons(hass)
    return LLMTools(
        tools=list(_ALL_TOOLS if writable else _READ_TOOLS),
        prompt=build_prompt(
            manager,
            speaker,
            persons.get(speaker.person_id) if speaker.person_id else None,
            sorted(persons.values()),
        ),
    )
