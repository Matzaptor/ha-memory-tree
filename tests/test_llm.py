"""The tools and the prompt, through the Assist API as an agent uses them."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest

from custom_components.memory_tree.const import SPEAKER_PROVIDERS
from homeassistant.core import HomeAssistant
from homeassistant.helpers import llm

from .conftest import House, Setup, assist, call, context, tool_names

ALL = {"browse", "search", "remember", "forget", "organize"}
READING = {"browse", "search"}


async def test_remember_and_recall(
    hass: HomeAssistant, house: House, setup: Setup
) -> None:
    """A person saves a fact and finds it again, also in a later conversation."""
    await setup()
    api = await assist(hass, context(house.anna))
    assert tool_names(api) == ALL
    # The model is told who lives here, to file what concerns them where they see it
    assert (
        "You are talking to Anna. The persons of this home are: Anna, Ben."
        in api.api_prompt
    )
    assert "home/ is read by all of them" in api.api_prompt
    assert "me/ is read by Anna only" in api.api_prompt

    saved = await call(
        api,
        "remember",
        path="me/health/allergies",
        text="Anna is allergic to nuts",
        description="What Anna cannot eat",
        pinned=True,
    )
    assert saved["path"] == "me/health/allergies"

    found = await call(api, "search", query="allergic nuts")
    assert [r["id"] for r in found["results"]] == [saved["saved"]]

    later = await assist(hass, context(house.anna))
    assert "Anna is allergic to nuts" in later.api_prompt
    assert "me/health - health" in later.api_prompt


async def test_personal_memories_are_private(
    hass: HomeAssistant, house: House, setup: Setup
) -> None:
    """Nobody else finds, reads, changes or even learns of a personal memory."""
    await setup(unknown_access="read_add")
    anna = await assist(hass, context(house.anna))
    saved = await call(
        anna,
        "remember",
        path="me/diary",
        text="Anna secretly likes opera",
        description="Private",
        pinned=True,
    )

    for llm_context in (
        context(house.ben),
        context(house.tablet),
        context(),
        context(house.anna, house.satellite),
    ):
        other = await assist(hass, llm_context)
        assert "opera" not in other.api_prompt
        assert "diary" not in other.api_prompt
        assert not (await call(other, "search", query="opera"))["results"]
        assert "error" in await call(other, "browse", path="me/diary")
        assert "error" in await call(other, "forget", id=saved["saved"])
        assert "error" in await call(
            other, "remember", path="home/x", text="y", replaces=saved["saved"]
        )
        trees = await call(other, "browse")
        assert "opera" not in str(trees)
        assert "diary" not in str(trees)


async def test_household_memories_are_shared(
    hass: HomeAssistant, house: House, setup: Setup
) -> None:
    """What one identified person says about the home, the others know."""
    await setup()
    await call(
        await assist(hass, context(house.anna)),
        "remember",
        path="home/waste",
        text="Plastic is collected on Tuesday",
        description="Waste collection",
    )
    ben = await assist(hass, context(house.ben))
    assert "home/waste - Waste collection" in ben.api_prompt
    listing = await call(ben, "browse", path="home/waste")
    assert listing["memories"][0]["text"] == "Plastic is collected on Tuesday"


@pytest.mark.parametrize("who", ["satellite", "tablet", "automation", "shared_user"])
async def test_closed_to_unknown_speakers(
    hass: HomeAssistant, house: House, setup: Setup, who: str
) -> None:
    """By default an unidentified speaker only reads common knowledge."""
    options = {"shared_users": [house.ben.id]} if who == "shared_user" else {}
    await setup(**options)
    anna = await assist(hass, context(house.anna))
    await call(
        anna,
        "remember",
        path="home/keys",
        text="The spare keys are in the blue vase",
        description="Where keys are",
    )
    await call(
        anna,
        "remember",
        path="commons/kitchen",
        text="Water boils at 100 degrees",
        description="Cooking facts",
    )
    llm_context = {
        "satellite": context(house.anna, house.satellite),
        "tablet": context(house.tablet),
        "automation": context(),
        "shared_user": context(house.ben),
    }[who]
    api = await assist(hass, llm_context)
    assert tool_names(api) == READING
    assert "You cannot save anything" in api.api_prompt
    assert "keys" not in api.api_prompt
    assert not (await call(api, "search", query="keys"))["results"]
    assert (await call(api, "search", query="water boils"))["results"]
    # A tool that was not offered is not there at all
    with pytest.raises(Exception, match="not found"):
        await call(api, "remember", path="commons/kitchen", text="no")


async def test_shared_device(hass: HomeAssistant, house: House, setup: Setup) -> None:
    """A device marked as shared identifies nobody, whoever is signed in."""
    await setup(shared_devices=[house.phone])
    api = await assist(hass, context(house.anna, house.phone))
    assert "You are talking to" not in api.api_prompt


async def test_read_add(hass: HomeAssistant, house: House, setup: Setup) -> None:
    """Unidentified speakers add unverified memories and touch only those."""
    await setup(unknown_access="read_add")
    anna = await assist(hass, context(house.anna))
    hers = await call(
        anna,
        "remember",
        path="home/waste",
        text="Plastic is collected on Tuesday",
        description="Waste collection",
    )
    voice = await assist(hass, context(device_id=house.satellite))
    assert tool_names(voice) == ALL
    assert "cannot keep personal memories" in voice.api_prompt
    # Nor the names of who lives here
    assert "persons of this home" not in voice.api_prompt

    added = await call(
        voice,
        "remember",
        path="home/attic/boxes",
        text="The decorations are in the attic",
        description="What is in the boxes",
        pinned=True,
    )
    listing = await call(voice, "browse", path="home/attic/boxes")
    assert listing["memories"] == [
        {
            "id": added["saved"],
            "text": "The decorations are in the attic",
            "unverified": True,
        }
    ]
    # Neither the memory nor the topic of a stranger reaches the system prompt
    assert "attic" not in (await assist(hass, context(house.anna))).api_prompt

    assert "error" in await call(voice, "forget", id=hers["saved"])
    assert "error" in await call(
        voice, "remember", path="home/waste", text="Friday", replaces=hers["saved"]
    )
    assert "error" in await call(voice, "organize", path="home/waste", name="bins")
    corrected = await call(
        voice,
        "remember",
        path="home/attic/boxes",
        text="The decorations are in the cellar",
        replaces=added["saved"],
    )
    assert corrected["saved"] == added["saved"]
    assert (await call(voice, "forget", id=added["saved"]))["forgotten"]


async def test_read_only_unknown(
    hass: HomeAssistant, house: House, setup: Setup
) -> None:
    """With read access the household memories are visible but fixed."""
    await setup(unknown_access="read")
    voice = await assist(hass, context(device_id=house.satellite))
    assert tool_names(voice) == READING
    assert "home/" in voice.api_prompt


async def test_who_gets_the_tools(
    hass: HomeAssistant, house: House, setup: Setup
) -> None:
    """AI tasks, MCP clients and other APIs get nothing."""
    await setup()
    for llm_context in (
        context(house.anna, assistant="ai_task"),
        context(house.anna, agent_id=None),
    ):
        api = await assist(hass, llm_context)
        assert not tool_names(api)
        assert "long-term memory" not in api.api_prompt
    admin = await llm.async_get_api(hass, "homeassistant", context(house.anna))
    assert not tool_names(admin)


async def test_not_loaded(hass: HomeAssistant, house: House, setup: Setup) -> None:
    """A conversation that outlives the integration gets an error, not a crash."""
    await setup()
    api = await assist(hass, context(house.anna))
    entry = hass.config_entries.async_entries("memory_tree")[0]
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert "not loaded" in (await call(api, "browse"))["error"]
    assert not tool_names(await assist(hass, context(house.anna)))


async def test_tools_follow_the_speaker_of_the_turn(
    hass: HomeAssistant, house: House, setup: Setup
) -> None:
    """The context of the latest sentence decides, not the one of the first."""
    await setup()
    api = await assist(hass, context(house.anna))
    await call(api, "remember", path="me/a", text="Mine", description="d")
    # Home Assistant keeps the tools for the conversation and refreshes the context
    api.llm_context = context(device_id=house.satellite)
    assert "error" in await call(api, "browse", path="me/a")


async def test_errors_reach_the_model(
    hass: HomeAssistant, house: House, setup: Setup
) -> None:
    """Every refusal comes back as a sentence the model can act on."""
    await setup()
    api = await assist(hass, context(house.anna))
    first = await call(
        api, "remember", path="home/a", text="The cat is Tom", description="d"
    )
    cases: list[tuple[str, dict[str, Any], str]] = [
        ("remember", {"path": "home/a", "text": "the cat is TOM."}, first["saved"]),
        ("remember", {"path": "home/a", "text": "PIN 123456"}, "never stored"),
        ("remember", {"path": "home/new", "text": "x"}, "description"),
        ("remember", {"path": "home", "text": "x"}, "branch"),
        ("remember", {"path": "nope/x", "text": "x"}, "No tree"),
        ("remember", {"path": "home/a", "text": "x", "expires": "soon"}, "YYYY"),
        ("remember", {"path": "home/a"}, "Wrong arguments"),
        ("browse", {"path": "home/none"}, "No such"),
        ("forget", {"id": "000000"}, "No such"),
        ("organize", {"path": "home"}, "not only the tree"),
    ]
    for tool, args, expected in cases:
        assert expected in (await call(api, tool, **args))["error"], (tool, args)


async def test_organize(hass: HomeAssistant, house: House, setup: Setup) -> None:
    """The agent keeps its own tree tidy."""
    await setup()
    api = await assist(hass, context(house.anna))
    made = await call(api, "organize", path="home/garden", description="Plants")
    assert made == {"path": "home/garden", "description": "Plants"}
    await call(api, "organize", path="home/outside", description="Outside")
    moved = await call(
        api,
        "organize",
        path="home/garden",
        name="plants",
        notes="Season by season",
        move_to="home/outside",
    )
    assert moved["path"] == "home/outside/plants"
    listing = await call(api, "browse", path="home/outside/plants")
    assert listing["notes"] == "Season by season"
    assert "error" in await call(api, "organize", path="home/outside", delete=True)
    assert await call(api, "organize", path="home/outside/plants", delete=True) == {
        "deleted": "home/outside/plants"
    }
    tree = await call(api, "browse", path="home")
    assert [t["path"] for t in tree["topics"]] == ["home/outside"]
    assert "error" in await call(api, "search", query="x", path="home/none")
    assert (await call(api, "search", query="x", path="home"))["hint"]


async def test_search_and_browse_details(
    hass: HomeAssistant, house: House, setup: Setup
) -> None:
    """Search stays inside a path; browse reports what it leaves out."""
    manager = await setup(unknown_access="read_add")
    api = await assist(hass, context(house.anna))
    await call(
        api,
        "remember",
        path="home/cats",
        text="Tom eats twice",
        description="Cats",
        expires="2999-01-01",
        pinned=True,
    )
    await call(api, "remember", path="home/dogs", text="Rex eats once", description="d")
    scoped = await call(api, "search", query="eats", path="home/cats")
    assert [r["path"] for r in scoped["results"]] == ["home/cats"]
    assert scoped["results"][0]["pinned"] is True
    assert scoped["results"][0]["expires"] == "2999-01-01"

    for number in range(101):
        await call(api, "remember", path="home/dogs", text=f"Fact number {number}")
    listing = await call(api, "browse", path="home/dogs")
    assert len(listing["memories"]) == 100
    assert listing["older_memories_not_listed"] == 2

    voice = await assist(hass, context(device_id=house.satellite))
    await call(voice, "remember", path="home/birds/x", text="y", description="Birds")
    topics = (await call(voice, "browse", path="home/birds"))["topics"]
    assert topics[0]["unverified"] is True
    assert len(manager.memories) == 104


async def test_prompt_budget(hass: HomeAssistant, house: House, setup: Setup) -> None:
    """A large memory does not grow the prompt without end."""
    await setup()
    api = await assist(hass, context(house.anna))
    for number in range(40):
        await call(
            api,
            "remember",
            path=f"home/topic {number:02}",
            text=f"Fact {number}",
            description="A rather long description of what goes here " * 3,
        )
    prompt = (await assist(hass, context(house.anna))).api_prompt
    assert "(more: use memory_tree__browse)" in prompt
    ours = prompt[prompt.index("You keep a long-term memory") :]
    assert len(ours) < 4000


type Provider = Callable[[HomeAssistant, llm.LLMContext], Any]


def _voice(**answer: Any) -> Provider:
    def provider(hass: HomeAssistant, llm_context: llm.LLMContext) -> Any:
        return {"person_id": "anna", "confidence": 0.9, "isolated": False, **answer}

    return provider


async def _by_voice(
    hass: HomeAssistant, house: House, provider: Provider
) -> llm.APIInstance:
    hass.data[SPEAKER_PROVIDERS] = {"voice_test": provider}
    return await assist(hass, context(device_id=house.satellite))


async def test_voice_is_ignored_unless_trusted(
    hass: HomeAssistant, house: House, setup: Setup
) -> None:
    """A recognised voice counts for nothing until the installer says so."""
    await setup()
    api = await _by_voice(hass, house, _voice(isolated=True))
    assert tool_names(api) == READING
    assert "You are talking to" not in api.api_prompt


async def test_voice_in_a_shared_conversation(
    hass: HomeAssistant, house: House, setup: Setup
) -> None:
    """Without isolation a voice writes for the household, never in private."""
    manager = await setup(trust_voice=True)
    api = await _by_voice(hass, house, _voice())
    assert tool_names(api) == ALL
    assert "You are talking to" not in api.api_prompt
    saved = await call(
        api, "remember", path="home/x", text="Said aloud", description="d"
    )
    assert manager.memories[saved["saved"]].source == "voice"
    assert manager.memories[saved["saved"]].author == "anna"
    assert "error" in await call(
        api, "remember", path="me/x", text="Private", description="d"
    )


async def test_voice_in_its_own_conversation(
    hass: HomeAssistant, house: House, setup: Setup
) -> None:
    """With isolation a recognised voice reaches its own memories."""
    await setup(trust_voice=True)
    app = await assist(hass, context(house.anna))
    await call(app, "remember", path="me/x", text="From the app", description="d")
    api = await _by_voice(hass, house, _voice(isolated=True))
    assert "You are talking to Anna." in api.api_prompt
    assert (await call(api, "search", query="app"))["results"]


@pytest.mark.parametrize(
    "provider",
    [
        lambda hass, llm_context: None,
        lambda hass, llm_context: "anna",
        lambda hass, llm_context: {"person_id": None},
        lambda hass, llm_context: {"person_id": "nobody"},
        lambda hass, llm_context: {"person_id": "anna", "confidence": "high"},
        lambda hass, llm_context: 1 / 0,
    ],
    ids=["silent", "not a mapping", "unrecognised", "no such person", "bad", "raises"],
)
async def test_voice_provider_that_names_nobody(
    hass: HomeAssistant, house: House, setup: Setup, provider: Provider
) -> None:
    """Whatever another integration answers, doubt means unknown."""
    await setup(trust_voice=True)
    api = await _by_voice(hass, house, provider)
    assert "You are talking to" not in api.api_prompt
    assert not (await call(api, "search", query="x"))["results"]
    assert "error" in await call(
        api, "remember", path="home/x", text="y", description="d"
    )


async def test_voice_without_providers(
    hass: HomeAssistant, house: House, setup: Setup
) -> None:
    """Trusting voices changes nothing until something recognises them."""
    await setup(trust_voice=True)
    api = await assist(hass, context(device_id=house.satellite))
    # Offered, because a later sentence may be recognised, and refused now
    assert tool_names(api) == ALL
    assert "error" in await call(
        api, "remember", path="home/x", text="y", description="d"
    )
