"""Commands of the review panel. Each one acts as the signed-in user."""

from __future__ import annotations

from collections.abc import Callable
from functools import wraps
from typing import Any

import probatio

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback

from .const import DOMAIN
from .errors import MemoryTreeError, invalid
from .identity import async_persons, async_speaker_for_user
from .manager import Manager
from .models import Audience, Branch, Memory, Owner, OwnerKind, Source
from .permissions import (
    Speaker,
    audiences,
    can_add,
    can_change_branch,
    can_change_memory,
)

type Handler = Callable[
    [HomeAssistant, websocket_api.ActiveConnection, dict[str, Any], Manager, Speaker],
    Any,
]


def _command(
    command: str,
    schema: dict[Any, Any] | None = None,
    *,
    admin: bool = False,
) -> Callable[[Handler], None]:
    """Register a command that receives the manager and who is asking."""

    def register(handler: Handler) -> None:
        @wraps(handler)
        @callback
        def handle(
            hass: HomeAssistant,
            connection: websocket_api.ActiveConnection,
            msg: dict[str, Any],
        ) -> None:
            entries = hass.config_entries.async_loaded_entries(DOMAIN)
            if not entries:
                connection.send_error(msg["id"], "not_loaded", "Not loaded.")
                return
            manager: Manager = entries[0].runtime_data
            speaker = async_speaker_for_user(
                hass, manager.settings, connection.user.id, Source.PANEL
            )
            if speaker.person_id is not None:
                manager.ensure_person_owner(
                    speaker.person_id, async_persons(hass).get(speaker.person_id, "")
                )
            try:
                result = handler(hass, connection, msg, manager, speaker)
            except MemoryTreeError as err:
                connection.send_error(msg["id"], err.code, str(err))
                return
            connection.send_result(msg["id"], result)

        wrapped: Any = handle
        if admin:
            wrapped = websocket_api.require_admin(wrapped)
        wrapped = websocket_api.websocket_command(
            {probatio.Required("type"): f"{DOMAIN}/{command}", **(schema or {})}
        )(wrapped)
        _COMMANDS.append(wrapped)

    return register


_COMMANDS: list[websocket_api.const.WebSocketCommandHandler] = []


def _memory(
    manager: Manager,
    speaker: Speaker,
    owner: Owner,
    memory: Memory,
    persons: dict[str, str],
) -> dict[str, Any]:
    return {
        "id": memory.id,
        "branch_id": memory.branch_id,
        "text": memory.text,
        "pinned": memory.pinned,
        "source": memory.source,
        "unverified": memory.unverified,
        "author": persons.get(memory.author) if memory.author else None,
        "updated": memory.updated,
        "expires": memory.expires,
        "audience": memory.audience,
        "editable": can_change_memory(
            speaker, owner, memory, manager.settings.unknown_access
        ),
    }


def _branch(
    manager: Manager, speaker: Speaker, owner: Owner, branch: Branch
) -> dict[str, Any]:
    full = manager.reads_all(speaker, owner)
    return {
        "id": branch.id,
        "parent_id": branch.parent_id,
        "name": branch.name,
        # Of a tree the speaker does not read, only the names on the way are shown
        "description": branch.description if full else "",
        "notes": branch.notes if full else "",
        "unverified": branch.unverified,
        "editable": can_change_branch(
            speaker, owner, branch, manager.settings.unknown_access
        ),
    }


def _readable_branches(
    manager: Manager, speaker: Speaker, owner: Owner, parent_id: str | None
) -> list[Branch]:
    found: list[Branch] = []
    for branch in manager.readable_children(speaker, owner, parent_id):
        found.append(branch)
        found += _readable_branches(manager, speaker, owner, branch.id)
    return found


def _owner(
    manager: Manager, speaker: Speaker, owner: Owner, persons: dict[str, str]
) -> dict[str, Any]:
    full = manager.reads_all(speaker, owner)
    unknown = manager.settings.unknown_access
    branches = _readable_branches(manager, speaker, owner, None)
    return {
        "id": owner.id,
        "key": manager.key_of(owner, speaker),
        "kind": owner.kind,
        "name": owner.name,
        "description": owner.description if full else "",
        "shared_only": not full,
        "audiences": list(audiences(speaker, owner, unknown)),
        "addable": can_add(speaker, owner, unknown),
        "deletable": speaker.identified
        and owner.kind is OwnerKind.SHARED
        and owner.id not in ("home", "commons")
        and not branches,
        "branches": [_branch(manager, speaker, owner, b) for b in branches],
        "memories": [
            _memory(manager, speaker, owner, m, persons)
            for b in branches
            # Who may edit a tree also sees what expired, to correct a wrong date
            for m in manager.readable_memories(speaker, b.id, expired=full)
        ],
    }


@_command("get")
def _get(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: Manager,
    speaker: Speaker,
) -> dict[str, Any]:
    persons = async_persons(hass)
    result: dict[str, Any] = {
        "identified": speaker.identified,
        "owners": [
            _owner(manager, speaker, o, persons) for o in manager.roots(speaker)
        ],
    }
    if connection.user.is_admin:
        result["detached"] = [
            {"id": owner.id, "name": owner.name, "memories": count}
            for owner, count in manager.detached()
        ]
        result["persons"] = [{"id": k, "name": v} for k, v in persons.items()]
    return result


@_command("export")
def _export(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: Manager,
    speaker: Speaker,
) -> dict[str, Any]:
    persons = async_persons(hass)
    owners = [_owner(manager, speaker, o, persons) for o in manager.roots(speaker)]
    for owner in owners:
        for key in ("addable", "deletable", "audiences"):
            del owner[key]
        for item in (*owner["branches"], *owner["memories"]):
            del item["editable"]
    return {"version": 1, "owners": owners}


@_command(
    "memory/save",
    {
        probatio.Required("branch_id"): str,
        probatio.Optional("memory_id"): str,
        probatio.Required("text"): str,
        probatio.Optional("pinned", default=False): bool,
        probatio.Optional("expires"): probatio.Any(None, str),
        probatio.Optional("audience"): probatio.Coerce(Audience),
    },
)
def _memory_save(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: Manager,
    speaker: Speaker,
) -> dict[str, Any]:
    branch = manager.get_branch(speaker, msg["branch_id"])
    owner = manager.owners[branch.owner_id]
    if "memory_id" in msg:
        memory = manager.update_memory(
            speaker,
            manager.get_memory(speaker, msg["memory_id"]),
            text=msg["text"],
            target=(owner, branch, []),
            pinned=msg["pinned"],
            expires=msg.get("expires"),
            clear_expiry="expires" in msg and not msg["expires"],
            audience=msg.get("audience"),
        )
    else:
        memory = manager.add_memory(
            speaker,
            owner,
            branch,
            [],
            msg["text"],
            pinned=msg["pinned"],
            expires=msg.get("expires"),
            audience=msg.get("audience", Audience.DEFAULT),
        )
    return {"id": memory.id}


@_command("memory/verify", {probatio.Required("memory_id"): str})
def _memory_verify(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: Manager,
    speaker: Speaker,
) -> None:
    manager.verify(speaker, manager.get_memory(speaker, msg["memory_id"]))


@_command("memory/delete", {probatio.Required("memory_id"): str})
def _memory_delete(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: Manager,
    speaker: Speaker,
) -> None:
    manager.forget(speaker, msg["memory_id"])


@_command(
    "branch/save",
    {
        probatio.Optional("owner_id"): str,
        probatio.Optional("parent_id"): probatio.Any(None, str),
        probatio.Optional("branch_id"): str,
        probatio.Required("name"): str,
        probatio.Required("description"): str,
        probatio.Optional("notes", default=""): str,
    },
)
def _branch_save(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: Manager,
    speaker: Speaker,
) -> dict[str, Any]:
    if "branch_id" in msg:
        branch = manager.update_branch(
            speaker,
            manager.get_branch(speaker, msg["branch_id"]),
            name=msg["name"],
            description=msg["description"],
            notes=msg["notes"],
        )
        return {"id": branch.id}
    owner = manager.get_owner(speaker, msg.get("owner_id", ""))
    parent = None
    if msg.get("parent_id"):
        parent = manager.get_branch(speaker, msg["parent_id"])
        if parent.owner_id != owner.id:
            raise invalid("The parent is in another tree.")
    branch = manager.create_branch(
        speaker, owner, parent, [msg["name"]], msg["description"], msg["notes"]
    )
    return {"id": branch.id}


@_command(
    "branch/delete",
    {
        probatio.Required("branch_id"): str,
        probatio.Optional("recursive", default=False): bool,
    },
)
def _branch_delete(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: Manager,
    speaker: Speaker,
) -> None:
    manager.delete_branch(
        speaker,
        manager.get_branch(speaker, msg["branch_id"]),
        recursive=msg["recursive"],
    )


@_command(
    "owner/add",
    {probatio.Required("name"): str, probatio.Required("description"): str},
)
def _owner_add(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: Manager,
    speaker: Speaker,
) -> dict[str, Any]:
    return {"id": manager.add_shared(speaker, msg["name"], msg["description"]).id}


@_command("owner/delete", {probatio.Required("owner_id"): str})
def _owner_delete(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: Manager,
    speaker: Speaker,
) -> None:
    manager.delete_shared(speaker, manager.get_owner(speaker, msg["owner_id"]))


@_command("detached/delete", {probatio.Required("owner_id"): str}, admin=True)
def _detached_delete(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: Manager,
    speaker: Speaker,
) -> None:
    manager.delete_detached(msg["owner_id"])


@_command(
    "detached/attach",
    {probatio.Required("owner_id"): str, probatio.Required("person_id"): str},
    admin=True,
)
def _detached_attach(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: Manager,
    speaker: Speaker,
) -> None:
    persons = async_persons(hass)
    if msg["person_id"] not in persons:
        raise invalid("No such person.")
    manager.attach_detached(
        msg["owner_id"], msg["person_id"], persons[msg["person_id"]]
    )


@callback
def _subscribe(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Tell the panel that something changed, without saying what."""
    entries = hass.config_entries.async_loaded_entries(DOMAIN)
    if not entries:
        connection.send_error(msg["id"], "not_loaded", "Not loaded.")
        return
    manager: Manager = entries[0].runtime_data

    @callback
    def notify() -> None:
        connection.send_message(websocket_api.event_message(msg["id"], {}))

    connection.subscriptions[msg["id"]] = manager.async_add_listener(notify)
    connection.send_result(msg["id"])


@callback
def async_register(hass: HomeAssistant) -> None:
    """Register the commands of the panel."""
    for command in _COMMANDS:
        websocket_api.async_register_command(hass, command)
    websocket_api.async_register_command(
        hass,
        websocket_api.websocket_command(
            {probatio.Required("type"): f"{DOMAIN}/subscribe"}
        )(_subscribe),
    )
