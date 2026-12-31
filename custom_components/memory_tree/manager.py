"""The memory tree: every read and write goes through here, with its speaker."""

from __future__ import annotations

from collections import deque
from collections.abc import Callable, Iterable, Mapping
from dataclasses import asdict, dataclass
from datetime import date, timedelta
import secrets
import time
from typing import Any

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util, slugify

from .const import (
    DOMAIN,
    EXPIRED_KEPT_DAYS,
    MAX_BRANCHES,
    MAX_DEPTH,
    MAX_DESCRIPTION,
    MAX_MEMORIES,
    MAX_NAME,
    MAX_NOTES,
    MAX_SHARED_OWNERS,
    MAX_TEXT,
    MAX_UNVERIFIED,
    OWN_ROOT,
    OWNER_COMMONS,
    OWNER_HOME,
    SEARCH_LIMIT,
    UNVERIFIED_WRITES_PER_HOUR,
    UnknownAccess,
)
from .errors import MemoryTreeError, forbidden, invalid, not_found
from .models import Branch, Memory, Owner, OwnerKind, Source
from .permissions import (
    Speaker,
    can_add,
    can_change_branch,
    can_change_memory,
    can_read,
)
from .search import normalize, score
from .sensitive import looks_sensitive

STORAGE_VERSION = 1
STORAGE_KEY = f"{DOMAIN}.data"
SAVE_DELAY = 1.0

_BUILT_IN = {
    OWNER_HOME: "Facts about this household and this house.",
    OWNER_COMMONS: "General knowledge that does not depend on the household.",
}


@dataclass(frozen=True, slots=True, kw_only=True)
class Settings:
    """The choices of the installer."""

    unknown_access: UnknownAccess = UnknownAccess.CLOSED
    trust_voice: bool = False
    shared_users: frozenset[str] = frozenset()
    shared_devices: frozenset[str] = frozenset()


def _line(value: str, field: str, limit: int, *, required: bool = True) -> str:
    """Return a single clean line: stored text must not shape the prompt."""
    text = " ".join(value.split())
    if required and not text:
        raise invalid(f"The {field} is empty.")
    if len(text) > limit:
        raise invalid(f"The {field} is longer than {limit} characters.")
    _refuse_secrets(text)
    return text


def _refuse_secrets(text: str) -> None:
    if looks_sensitive(text):
        raise MemoryTreeError(
            "sensitive",
            "Not saved: this looks like a password, a code or bank data, which are "
            "never stored. Tell the user.",
        )


def _name(value: str) -> str:
    name = _line(value, "name", MAX_NAME)
    if "/" in name or not normalize(name):
        raise invalid(f"'{name}' is not a valid name: use words, without '/'.")
    return name


def _date(value: str | None) -> str | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError as err:
        raise invalid("The expiry date must be written as YYYY-MM-DD.") from err


def _new_id(taken: Mapping[str, object], size: int) -> str:
    while (value := secrets.token_hex(size)) in taken:
        pass
    return value


class Manager:
    """Hold the memories in memory and save them to the storage of Home Assistant."""

    def __init__(self, hass: HomeAssistant, settings: Settings) -> None:
        """Create an empty manager; call async_load before using it."""
        self.hass = hass
        self.settings = settings
        self.owners: dict[str, Owner] = {}
        self.branches: dict[str, Branch] = {}
        self.memories: dict[str, Memory] = {}
        self._store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, STORAGE_KEY, private=True, atomic_writes=True
        )
        self._listeners: set[Callable[[], None]] = set()
        self._unverified_writes: deque[float] = deque()

    # Storage

    async def async_load(self) -> None:
        """Read the stored memories and add the built-in owners."""
        data = await self._store.async_load() or {}
        for item in data.get("owners", []):
            owner = Owner(**{**item, "kind": OwnerKind(item["kind"])})
            self.owners[owner.id] = owner
        for item in data.get("branches", []):
            branch = Branch(**item)
            self.branches[branch.id] = branch
        for item in data.get("memories", []):
            memory = Memory(**{**item, "source": Source(item["source"])})
            self.memories[memory.id] = memory
        for owner_id, description in _BUILT_IN.items():
            self.owners.setdefault(
                owner_id,
                Owner(
                    id=owner_id,
                    kind=OwnerKind.SHARED,
                    name=owner_id,
                    description=description,
                ),
            )
        self.purge_expired()

    @callback
    def _data(self) -> dict[str, Any]:
        return {
            "owners": [asdict(item) for item in self.owners.values()],
            "branches": [asdict(item) for item in self.branches.values()],
            "memories": [asdict(item) for item in self.memories.values()],
        }

    async def async_flush(self) -> None:
        """Write any pending change now."""
        await self._store.async_save(self._data())

    async def async_remove(self) -> None:
        """Delete the stored memories."""
        await self._store.async_remove()

    @callback
    def async_add_listener(self, listener: Callable[[], None]) -> Callable[[], None]:
        """Call the listener after every change."""
        self._listeners.add(listener)

        @callback
        def remove() -> None:
            self._listeners.discard(listener)

        return remove

    @callback
    def _changed(self) -> None:
        self._store.async_delay_save(self._data, SAVE_DELAY)
        for listener in list(self._listeners):
            listener()

    # Reading

    def person_owner(self, person_id: str) -> Owner | None:
        """Return the owner of a person."""
        return next((o for o in self.owners.values() if o.person_id == person_id), None)

    def ensure_person_owner(self, person_id: str, name: str) -> Owner:
        """Return the owner of a person, creating it the first time."""
        if owner := self.person_owner(person_id):
            return owner
        owner = Owner(
            id=_new_id(self.owners, 8),
            kind=OwnerKind.PERSON,
            name=name,
            person_id=person_id,
        )
        self.owners[owner.id] = owner
        self._changed()
        return owner

    def roots(self, speaker: Speaker) -> list[Owner]:
        """Return the owners the speaker may read, their own first."""
        order = {OWNER_HOME: 1, OWNER_COMMONS: 2}
        return sorted(
            (
                o
                for o in self.owners.values()
                if can_read(speaker, o, self.settings.unknown_access)
            ),
            key=lambda o: (
                0 if o.kind is OwnerKind.PERSON else order.get(o.id, 3),
                o.name.casefold(),
            ),
        )

    def key_of(self, owner: Owner) -> str:
        """Return the first element of the paths of an owner the speaker can read."""
        if owner.kind is OwnerKind.PERSON:
            # A speaker reads no other personal tree than their own
            return OWN_ROOT
        return owner.id if owner.id in _BUILT_IN else slugify(owner.name)

    def children(self, owner_id: str, parent_id: str | None) -> list[Branch]:
        """Return the branches right under an owner or a branch."""
        return sorted(
            (
                b
                for b in self.branches.values()
                if b.owner_id == owner_id and b.parent_id == parent_id
            ),
            key=lambda b: b.name.casefold(),
        )

    def memories_in(self, branch_id: str, *, expired: bool = False) -> list[Memory]:
        """Return the memories of a branch, the oldest first."""
        today = dt_util.now().date().isoformat()
        return sorted(
            (
                m
                for m in self.memories.values()
                if m.branch_id == branch_id
                and (expired or m.expires is None or m.expires >= today)
            ),
            key=lambda m: (m.created, m.id),
        )

    def path(self, branch: Branch) -> str:
        """Return the path of a branch, as the tools write it."""
        names = [branch.name]
        current = branch
        while current.parent_id is not None:
            current = self.branches[current.parent_id]
            names.append(current.name)
        names.append(self.key_of(self.owners[branch.owner_id]))
        return "/".join(reversed(names))

    def get_owner(self, speaker: Speaker, owner_id: str) -> Owner:
        """Return an owner the speaker may read."""
        owner = self.owners.get(owner_id)
        if owner is None or not can_read(speaker, owner, self.settings.unknown_access):
            raise not_found("tree")
        return owner

    def get_branch(self, speaker: Speaker, branch_id: str) -> Branch:
        """Return a branch the speaker may read."""
        branch = self.branches.get(branch_id)
        if branch is None or not can_read(
            speaker, self.owners[branch.owner_id], self.settings.unknown_access
        ):
            raise not_found("branch")
        return branch

    def get_memory(self, speaker: Speaker, memory_id: str) -> Memory:
        """Return a memory the speaker may read."""
        memory = self.memories.get(memory_id)
        if memory is None:
            raise not_found("memory")
        owner = self.owners[self.branches[memory.branch_id].owner_id]
        if not can_read(speaker, owner, self.settings.unknown_access):
            raise not_found("memory")
        return memory

    def _root(self, speaker: Speaker, key: str) -> Owner:
        wanted = normalize(key)
        for owner in self.roots(speaker):
            if normalize(self.key_of(owner)) == wanted:
                return owner
        raise MemoryTreeError(
            "not_found",
            f"No tree '{key}'. Use one of: "
            + ", ".join(self.key_of(o) for o in self.roots(speaker)),
        )

    def _child(self, owner_id: str, parent_id: str | None, name: str) -> Branch | None:
        wanted = normalize(name)
        return next(
            (
                b
                for b in self.children(owner_id, parent_id)
                if normalize(b.name) == wanted
            ),
            None,
        )

    def _walk(
        self, speaker: Speaker, path: str
    ) -> tuple[Owner, Branch | None, list[str]]:
        """Return the owner, the deepest existing branch and the missing names."""
        parts = [part.strip() for part in path.split("/") if part.strip()]
        if not parts:
            raise invalid("The path is empty.")
        owner = self._root(speaker, parts[0])
        branch: Branch | None = None
        for index, part in enumerate(parts[1:], start=1):
            child = self._child(owner.id, branch.id if branch else None, part)
            if child is None:
                return owner, branch, parts[index:]
            branch = child
        return owner, branch, []

    def resolve(self, speaker: Speaker, path: str) -> tuple[Owner, Branch | None]:
        """Return the owner and the branch of an existing path."""
        owner, branch, missing = self._walk(speaker, path)
        if missing:
            raise not_found(f"branch '{path}'")
        return owner, branch

    def search(
        self, speaker: Speaker, query: str, path: str | None = None
    ) -> list[Memory]:
        """Return the memories that share words with the query, best first."""
        roots = self.roots(speaker)
        branches = [
            b for b in self.branches.values() if b.owner_id in {o.id for o in roots}
        ]
        if path:
            owner, top = self.resolve(speaker, path)
            branches = [b for b in branches if b.owner_id == owner.id]
            if top:
                inside = self._subtree(top)
                branches = [b for b in branches if b.id in inside]
        found: list[tuple[int, str, str, Memory]] = []
        for branch in branches:
            labels = [self.path(branch), branch.description]
            for memory in self.memories_in(branch.id):
                hits = score(query, [memory.text, *labels])
                if hits:
                    in_text = score(query, [memory.text])
                    found.append((hits + in_text, memory.updated, memory.id, memory))
        found.sort(key=lambda item: item[:3], reverse=True)
        return [item[3] for item in found[:SEARCH_LIMIT]]

    def _subtree(self, branch: Branch) -> set[str]:
        ids = {branch.id}
        for child in self.children(branch.owner_id, branch.id):
            ids |= self._subtree(child)
        return ids

    def _depth(self, branch: Branch | None) -> int:
        depth = 0
        while branch is not None:
            depth += 1
            branch = self.branches[branch.parent_id] if branch.parent_id else None
        return depth

    def _height(self, branch: Branch) -> int:
        return 1 + max(
            (self._height(c) for c in self.children(branch.owner_id, branch.id)),
            default=0,
        )

    # Writing

    def _source(self, speaker: Speaker) -> Source:
        return speaker.source if speaker.identified else Source.UNKNOWN

    def _check_add(self, speaker: Speaker, owner: Owner) -> None:
        if not can_add(speaker, owner, self.settings.unknown_access):
            raise forbidden(
                "An unidentified speaker cannot write here."
                if not speaker.identified
                else "You cannot write here."
            )

    def _check_rate(self, speaker: Speaker) -> None:
        """Count one write of an unidentified speaker, or refuse it."""
        if speaker.identified:
            return
        now = time.monotonic()
        while self._unverified_writes and now - self._unverified_writes[0] > 3600:
            self._unverified_writes.popleft()
        if len(self._unverified_writes) >= UNVERIFIED_WRITES_PER_HOUR:
            raise MemoryTreeError(
                "rate_limit",
                "Too many changes by unidentified speakers in the last hour.",
            )
        self._unverified_writes.append(now)

    def _check_duplicate(
        self, owner: Owner, text: str, ignore: str | None = None
    ) -> None:
        wanted = normalize(text)
        today = dt_util.now().date().isoformat()
        for memory in self.memories.values():
            if (
                memory.id != ignore
                and normalize(memory.text) == wanted
                and self.branches[memory.branch_id].owner_id == owner.id
                and (memory.expires is None or memory.expires >= today)
            ):
                path = self.path(self.branches[memory.branch_id])
                raise MemoryTreeError(
                    "duplicate",
                    f"Already saved as memory {memory.id} in {path}.",
                )

    def _check_room(self, speaker: Speaker, new_branches: int) -> None:
        if len(self.memories) >= MAX_MEMORIES:
            raise MemoryTreeError("limit", "The memory is full.")
        if len(self.branches) + new_branches > MAX_BRANCHES:
            raise MemoryTreeError("limit", "There are too many branches.")
        if (
            not speaker.identified
            and sum(m.unverified for m in self.memories.values()) >= MAX_UNVERIFIED
        ):
            raise MemoryTreeError(
                "limit", "There are too many unverified memories to review."
            )

    def _new_branches(
        self,
        speaker: Speaker,
        owner: Owner,
        parent: Branch | None,
        names: list[str],
        description: str | None,
    ) -> list[Branch]:
        """Build, without storing them, the branches that a path is missing."""
        if self._depth(parent) + len(names) > MAX_DEPTH:
            raise invalid(f"A tree has at most {MAX_DEPTH} levels of branches.")
        if names and not (description and description.strip()):
            raise invalid(
                "This creates a new branch: pass its description, a few words on "
                "what belongs in it."
            )
        created: list[Branch] = []
        taken: dict[str, object] = dict(self.branches)
        for index, raw in enumerate(names):
            name = _name(raw)
            text = description if index == len(names) - 1 else name
            branch = Branch(
                id=_new_id(taken, 4),
                owner_id=owner.id,
                parent_id=created[-1].id
                if created
                else (parent.id if parent else None),
                name=name,
                description=_line(text or name, "description", MAX_DESCRIPTION),
                unverified=not speaker.identified,
            )
            taken[branch.id] = branch
            created.append(branch)
        return created

    def add_memory(
        self,
        speaker: Speaker,
        owner: Owner,
        parent: Branch | None,
        missing: list[str],
        text: str,
        *,
        description: str | None = None,
        pinned: bool = False,
        expires: str | None = None,
    ) -> Memory:
        """Store a memory in a branch, creating the missing ones."""
        self._check_add(speaker, owner)
        if parent is None and not missing:
            raise invalid("A memory goes in a branch: add a topic to the path.")
        text = _line(text, "text", MAX_TEXT)
        expires = _date(expires)
        branches = self._new_branches(speaker, owner, parent, missing, description)
        self._check_duplicate(owner, text)
        self._check_room(speaker, len(branches))
        self._check_rate(speaker)
        for branch in branches:
            self.branches[branch.id] = branch
        now = dt_util.utcnow().isoformat()
        memory = Memory(
            id=_new_id(self.memories, 3),
            branch_id=branches[-1].id if branches else parent.id,  # type: ignore[union-attr]
            text=text,
            source=self._source(speaker),
            author=speaker.person_id,
            created=now,
            updated=now,
            # What nobody vouches for never goes in the prompt
            pinned=pinned and speaker.identified,
            expires=expires,
        )
        self.memories[memory.id] = memory
        self._changed()
        return memory

    def update_memory(
        self,
        speaker: Speaker,
        memory: Memory,
        *,
        text: str | None = None,
        target: tuple[Owner, Branch | None, list[str]] | None = None,
        description: str | None = None,
        pinned: bool | None = None,
        expires: str | None = None,
        clear_expiry: bool = False,
    ) -> Memory:
        """Rewrite or move a memory. It takes the author of the change."""
        source_owner = self.owners[self.branches[memory.branch_id].owner_id]
        if not can_change_memory(
            speaker, source_owner, memory, self.settings.unknown_access
        ):
            raise forbidden("You cannot change this memory.")
        new_text = memory.text if text is None else _line(text, "text", MAX_TEXT)
        new_expiry = _date(expires) if expires else memory.expires
        owner, parent, missing = target or (
            source_owner,
            self.branches[memory.branch_id],
            [],
        )
        self._check_add(speaker, owner)
        if parent is None and not missing:
            raise invalid("A memory goes in a branch: add a topic to the path.")
        branches = self._new_branches(speaker, owner, parent, missing, description)
        self._check_duplicate(owner, new_text, ignore=memory.id)
        if len(self.branches) + len(branches) > MAX_BRANCHES:
            raise MemoryTreeError("limit", "There are too many branches.")
        self._check_rate(speaker)
        for branch in branches:
            self.branches[branch.id] = branch
        memory.branch_id = branches[-1].id if branches else parent.id  # type: ignore[union-attr]
        memory.text = new_text
        memory.expires = None if clear_expiry else new_expiry
        memory.source = self._source(speaker)
        memory.author = speaker.person_id
        memory.updated = dt_util.utcnow().isoformat()
        if not speaker.identified:
            memory.pinned = False
        elif pinned is not None:
            memory.pinned = pinned
        self._changed()
        return memory

    def delete_memory(self, speaker: Speaker, memory: Memory) -> None:
        """Forget a memory."""
        owner = self.owners[self.branches[memory.branch_id].owner_id]
        if not can_change_memory(speaker, owner, memory, self.settings.unknown_access):
            raise forbidden("You cannot delete this memory.")
        self._check_rate(speaker)
        del self.memories[memory.id]
        self._changed()

    def create_branch(
        self,
        speaker: Speaker,
        owner: Owner,
        parent: Branch | None,
        names: list[str],
        description: str | None,
        notes: str = "",
    ) -> Branch:
        """Create the branches of a path and return the last one."""
        self._check_add(speaker, owner)
        if not names or self._child(owner.id, parent.id if parent else None, names[0]):
            raise invalid("This branch already exists.")
        notes = self._notes(notes)
        branches = self._new_branches(speaker, owner, parent, names, description)
        if len(self.branches) + len(branches) > MAX_BRANCHES:
            raise MemoryTreeError("limit", "There are too many branches.")
        self._check_rate(speaker)
        branches[-1].notes = notes if speaker.identified else ""
        for branch in branches:
            self.branches[branch.id] = branch
        self._changed()
        return branches[-1]

    def _notes(self, notes: str) -> str:
        notes = notes.strip()
        if len(notes) > MAX_NOTES:
            raise invalid(f"The notes are longer than {MAX_NOTES} characters.")
        _refuse_secrets(" ".join(notes.split()))
        return notes

    def _check_change_branch(self, speaker: Speaker, branch: Branch) -> None:
        owner = self.owners[branch.owner_id]
        if not can_change_branch(speaker, owner, branch, self.settings.unknown_access):
            raise forbidden("Only an identified person can change a branch.")

    def update_branch(
        self,
        speaker: Speaker,
        branch: Branch,
        *,
        name: str | None = None,
        description: str | None = None,
        notes: str | None = None,
        target: tuple[Owner, Branch | None] | None = None,
    ) -> Branch:
        """Describe, rename or move a branch. The change confirms it."""
        self._check_change_branch(speaker, branch)
        owner, parent = target or (
            self.owners[branch.owner_id],
            self.branches[branch.parent_id] if branch.parent_id else None,
        )
        self._check_add(speaker, owner)
        new_name = branch.name if name is None else _name(name)
        new_description = (
            branch.description
            if description is None
            else _line(description, "description", MAX_DESCRIPTION)
        )
        new_notes = branch.notes if notes is None else self._notes(notes)
        subtree = self._subtree(branch)
        if parent is not None and parent.id in subtree:
            raise invalid("A branch cannot be moved inside itself.")
        if self._depth(parent) + self._height(branch) > MAX_DEPTH:
            raise invalid(f"A tree has at most {MAX_DEPTH} levels of branches.")
        sibling = self._child(owner.id, parent.id if parent else None, new_name)
        if sibling is not None and sibling.id != branch.id:
            raise invalid(f"There is already a branch '{new_name}' there.")
        for branch_id in subtree:
            self.branches[branch_id].owner_id = owner.id
        branch.parent_id = parent.id if parent else None
        branch.name = new_name
        branch.description = new_description
        branch.notes = new_notes
        branch.unverified = False
        self._changed()
        return branch

    def delete_branch(
        self, speaker: Speaker, branch: Branch, *, recursive: bool = False
    ) -> None:
        """Delete an empty branch, or with recursive all that is under it."""
        self._check_change_branch(speaker, branch)
        subtree = self._subtree(branch)
        inside = [m.id for m in self.memories.values() if m.branch_id in subtree]
        if not recursive and (inside or len(subtree) > 1):
            raise invalid("The branch is not empty: delete or move its content first.")
        for memory_id in inside:
            del self.memories[memory_id]
        for branch_id in subtree:
            del self.branches[branch_id]
        self._changed()

    def verify(self, speaker: Speaker, item: Memory | Branch) -> None:
        """Confirm what an unidentified speaker added."""
        if isinstance(item, Branch):
            self.update_branch(speaker, item)
            return
        if not speaker.identified:
            raise forbidden("Only an identified person can confirm a memory.")
        self.update_memory(speaker, item)

    # Path operations, used by the tools

    def remember(
        self,
        speaker: Speaker,
        path: str,
        text: str,
        *,
        replaces: str | None = None,
        description: str | None = None,
        pinned: bool | None = None,
        expires: str | None = None,
    ) -> Memory:
        """Add a memory at a path, or replace an existing one."""
        target = self._walk(speaker, path)
        if replaces:
            return self.update_memory(
                speaker,
                self.get_memory(speaker, replaces),
                text=text,
                target=target,
                description=description,
                pinned=pinned,
                expires=expires,
            )
        return self.add_memory(
            speaker,
            *target,
            text,
            description=description,
            pinned=bool(pinned),
            expires=expires,
        )

    def forget(self, speaker: Speaker, memory_id: str) -> Memory:
        """Delete a memory by its id."""
        memory = self.get_memory(speaker, memory_id)
        self.delete_memory(speaker, memory)
        return memory

    def organize(
        self,
        speaker: Speaker,
        path: str,
        *,
        name: str | None = None,
        description: str | None = None,
        notes: str | None = None,
        move_to: str | None = None,
        delete: bool = False,
    ) -> Branch | None:
        """Create, describe, rename, move or delete an empty branch."""
        owner, branch, missing = self._walk(speaker, path)
        if missing:
            if delete or move_to or name:
                raise not_found(f"branch '{path}'")
            return self.create_branch(
                speaker, owner, branch, missing, description, notes or ""
            )
        if branch is None:
            raise invalid("Give a branch, not only the tree.")
        if delete:
            self.delete_branch(speaker, branch)
            return None
        target = self.resolve(speaker, move_to) if move_to else None
        return self.update_branch(
            speaker,
            branch,
            name=name,
            description=description,
            notes=notes,
            target=target,
        )

    # Owners

    def add_shared(self, speaker: Speaker, name: str, description: str) -> Owner:
        """Add a tree that the household shares."""
        if not speaker.identified:
            raise forbidden("Only an identified person can add a shared tree.")
        name = _name(name)
        description = _line(description, "description", MAX_DESCRIPTION)
        shared = [o for o in self.owners.values() if o.kind is OwnerKind.SHARED]
        if len(shared) >= MAX_SHARED_OWNERS:
            raise MemoryTreeError("limit", "There are too many shared trees.")
        key = slugify(name)
        if key == OWN_ROOT or any(
            normalize(self.key_of(o)) == normalize(key) for o in shared
        ):
            raise invalid(f"The name '{name}' is already used.")
        owner = Owner(
            id=_new_id(self.owners, 8),
            kind=OwnerKind.SHARED,
            name=name,
            description=description,
        )
        self.owners[owner.id] = owner
        self._changed()
        return owner

    def delete_shared(self, speaker: Speaker, owner: Owner) -> None:
        """Delete an empty shared tree that is not built in."""
        if not speaker.identified:
            raise forbidden("Only an identified person can delete a shared tree.")
        if owner.kind is not OwnerKind.SHARED or owner.id in _BUILT_IN:
            raise forbidden("This tree cannot be deleted.")
        if self.children(owner.id, None):
            raise invalid("The tree is not empty: delete its branches first.")
        del self.owners[owner.id]
        self._changed()

    # Removed persons

    def reconcile(self, persons: Mapping[str, str]) -> None:
        """Detach the trees of persons that no longer exist, given id to name."""
        changed = False
        for owner in list(self.owners.values()):
            if owner.person_id is None:
                continue
            if owner.person_id in persons:
                if owner.name != persons[owner.person_id]:
                    owner.name = persons[owner.person_id]
                    changed = True
                continue
            changed = True
            owner.person_id = None
            owner.detached = True
            if not self.children(owner.id, None):
                del self.owners[owner.id]
        if changed:
            self._changed()

    def detached(self) -> list[tuple[Owner, int]]:
        """Return the detached trees with how many memories they hold."""
        return [
            (owner, sum(1 for _ in self._memories_of(owner)))
            for owner in self.owners.values()
            if owner.detached
        ]

    def _memories_of(self, owner: Owner) -> Iterable[Memory]:
        return (
            m
            for m in self.memories.values()
            if self.branches[m.branch_id].owner_id == owner.id
        )

    def _detached_owner(self, owner_id: str) -> Owner:
        owner = self.owners.get(owner_id)
        if owner is None or not owner.detached:
            raise not_found("detached tree")
        return owner

    def delete_detached(self, owner_id: str) -> None:
        """Delete the tree of a removed person. For administrators."""
        owner = self._detached_owner(owner_id)
        for memory in list(self._memories_of(owner)):
            del self.memories[memory.id]
        for branch in list(self.branches.values()):
            if branch.owner_id == owner.id:
                del self.branches[branch.id]
        del self.owners[owner.id]
        self._changed()

    def attach_detached(self, owner_id: str, person_id: str, name: str) -> None:
        """Give the tree of a removed person to a person. For administrators."""
        owner = self._detached_owner(owner_id)
        target = self.person_owner(person_id)
        if target is None:
            owner.person_id = person_id
            owner.name = name
            owner.detached = False
            self._changed()
            return
        for branch in self.children(owner.id, None):
            new_name, number = branch.name, 1
            while self._child(target.id, None, new_name):
                number += 1
                new_name = f"{branch.name[: MAX_NAME - 5]} ({number})"
            branch.name = new_name
            for branch_id in self._subtree(branch):
                self.branches[branch_id].owner_id = target.id
        del self.owners[owner.id]
        self._changed()

    # Housekeeping

    def purge_expired(self) -> None:
        """Delete the memories that expired long ago."""
        limit = (dt_util.now().date() - timedelta(days=EXPIRED_KEPT_DAYS)).isoformat()
        old = [m.id for m in self.memories.values() if m.expires and m.expires < limit]
        for memory_id in old:
            del self.memories[memory_id]
        if old:
            self._changed()
