"""End to end: a real Home Assistant container, the Anthropic integration, a real model.

Starts a throwaway container from the official image, installs the integration from this
repository, creates two persons and a shared account, and talks to the agent as each of
them. Checks look at what was stored, not only at what the model answered.

    ANTHROPIC_API_KEY=... python evals/e2e.py --version 2026.12.4

The key is billed. It is sent only to the container, which listens on 127.0.0.1 and is
deleted together with its volume at the end. Requires Docker and aiohttp.
"""

from __future__ import annotations

import argparse
import ast
import asyncio
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import tempfile
import time
from typing import Any

import aiohttp

ROOT = Path(__file__).resolve().parent.parent
IMAGE = "ghcr.io/home-assistant/home-assistant"
CONFIGURATION = """\
default_config:
logger:
  default: warning
  logs:
    homeassistant.components.anthropic: debug
    custom_components.memory_tree: debug
"""
# USD per million tokens of Claude Haiku 5.5, prompts up to 100k tokens
PRICE = {
    "uncached_input_tokens": 0.10,
    "cache_creation_input_tokens": 0.125,
    "cached_input_tokens": 0.01,
    "output_tokens": 0.50,
}


def docker(*args: str) -> str:
    """Run a docker command and return its output."""
    return subprocess.run(
        ["docker", *args], check=True, capture_output=True, text=True
    ).stdout


class Socket:
    """The websocket API as one signed-in user."""

    def __init__(self, ws: aiohttp.ClientWebSocketResponse) -> None:
        """Wrap an authenticated connection."""
        self._ws = ws
        self._id = 0

    async def send(self, command: str, **data: Any) -> Any:
        """Send a command and return its result."""
        self._id += 1
        await self._ws.send_json({"id": self._id, "type": command, **data})
        while True:
            message = await self._ws.receive_json(timeout=120)
            if message.get("id") == self._id and message["type"] == "result":
                if not message["success"]:
                    raise RuntimeError(f"{command}: {message['error']}")
                return message["result"]


class Home:
    """The container under test."""

    def __init__(self, session: aiohttp.ClientSession, port: int) -> None:
        """Remember where it listens."""
        self.session = session
        self.url = f"http://127.0.0.1:{port}"
        self.client_id = f"{self.url}/"
        self.sockets: list[aiohttp.ClientWebSocketResponse] = []
        self.tokens: dict[str, dict[str, Any]] = {}

    async def wait(self) -> None:
        """Wait until Home Assistant answers."""
        deadline = time.monotonic() + 300
        while time.monotonic() < deadline:
            try:
                async with self.session.get(f"{self.url}/manifest.json") as response:
                    if response.status == 200:
                        return
            except aiohttp.ClientError:
                pass
            await asyncio.sleep(2)
        raise TimeoutError("Home Assistant did not start")

    async def post(self, path: str, token: str | None = None, **kwargs: Any) -> Any:
        """Post to the REST API."""
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        async with self.session.post(
            self.url + path, headers=headers, **kwargs
        ) as response:
            if response.status >= 400:
                raise RuntimeError(f"POST {path}: {response.status}")
            return await response.json()

    async def _token(self, code: str) -> dict[str, Any]:
        tokens: dict[str, Any] = await self.post(
            "/auth/token",
            data={
                "grant_type": "authorization_code",
                "code": code,
                "client_id": self.client_id,
            },
        )
        return tokens

    async def onboard(self, password: str) -> None:
        """Create the owner, Anna."""
        result = await self.post(
            "/api/onboarding/users",
            json={
                "client_id": self.client_id,
                "name": "Anna",
                "username": "anna",
                "password": password,
                "language": "en",
            },
        )
        self.tokens["anna"] = await self._token(result["auth_code"])
        token = self.tokens["anna"]["access_token"]
        for step in ("core_config", "analytics"):
            await self.post(f"/api/onboarding/{step}", token, json={})
        # Without this step the frontend keeps showing the onboarding
        await self.post(
            "/api/onboarding/integration",
            token,
            json={"client_id": self.client_id, "redirect_uri": self.client_id},
        )

    async def login(self, username: str, password: str) -> None:
        """Sign in a user created by the owner."""
        flow = await self.post(
            "/auth/login_flow",
            json={
                "client_id": self.client_id,
                "handler": ["homeassistant", None],
                "redirect_uri": self.client_id,
            },
        )
        done = await self.post(
            f"/auth/login_flow/{flow['flow_id']}",
            json={
                "client_id": self.client_id,
                "username": username,
                "password": password,
            },
        )
        self.tokens[username] = await self._token(done["result"])

    async def socket(self, user: str) -> Socket:
        """Open a websocket as a user."""
        ws = await self.session.ws_connect(f"{self.url}/api/websocket")
        self.sockets.append(ws)
        await ws.receive_json()
        await ws.send_json(
            {"type": "auth", "access_token": self.tokens[user]["access_token"]}
        )
        if (await ws.receive_json())["type"] != "auth_ok":
            raise RuntimeError(f"cannot sign in as {user}")
        return Socket(ws)

    async def add_integration(self, domain: str, data: dict[str, Any]) -> None:
        """Set up an integration through its config flow."""
        token = self.tokens["anna"]["access_token"]
        flow = await self.post(
            "/api/config/config_entries/flow", token, json={"handler": domain}
        )
        done = await self.post(
            f"/api/config/config_entries/flow/{flow['flow_id']}", token, json=data
        )
        if done["type"] != "create_entry":
            raise RuntimeError(f"{domain}: {done.get('errors') or done['type']}")


class Report:
    """Collect the checks."""

    def __init__(self) -> None:
        """Start empty."""
        self.failed: list[str] = []

    def check(self, name: str, passed: bool, detail: str = "") -> None:
        """Print and remember the outcome of one check."""
        print(f"  [{'PASS' if passed else 'FAIL'}] {name}", flush=True)
        if detail:
            print(f"         {detail}", flush=True)
        if not passed:
            self.failed.append(name)


async def memories(socket: Socket) -> list[dict[str, Any]]:
    """Return what the panel shows a user, with the tree of each memory."""
    data = await socket.send("memory_tree/get")
    return [
        {**memory, "tree": owner["key"]}
        for owner in data["owners"]
        for memory in owner["memories"]
    ]


def matching(items: list[dict[str, Any]], pattern: str) -> list[dict[str, Any]]:
    """Return the memories whose text matches."""
    return [m for m in items if re.search(pattern, m["text"], re.IGNORECASE)]


async def share(socket: Socket, pattern: str, audience: str) -> None:
    """Choose in the panel who hears a memory."""
    memory = matching(await memories(socket), pattern)[0]
    await socket.send(
        "memory_tree/memory/save",
        memory_id=memory["id"],
        branch_id=memory["branch_id"],
        text=memory["text"],
        pinned=memory["pinned"],
        audience=audience,
    )


class Agent:
    """Talk to the conversation agent."""

    def __init__(self, agent_id: str) -> None:
        """Remember which agent to ask."""
        self.agent_id = agent_id

    async def say(
        self, socket: Socket, text: str, conversation: str | None = None
    ) -> tuple[str, str]:
        """Say a sentence and return the answer and the conversation id."""
        result = await socket.send(
            "conversation/process",
            text=text,
            language="en",
            agent_id=self.agent_id,
            **({"conversation_id": conversation} if conversation else {}),
        )
        response = result["response"]
        speech = response["speech"]["plain"]["speech"]
        print(f"  > {text}\n  < {' '.join(speech.split())}", flush=True)
        if response["response_type"] == "error":
            raise RuntimeError(f"the agent failed: {speech}")
        return speech, result["conversation_id"]


def spent(container: str) -> tuple[float, dict[str, int], int]:
    """Add up the usage that the Anthropic integration logs."""
    logs = subprocess.run(
        ["docker", "logs", container], check=True, capture_output=True, text=True
    )
    total = dict.fromkeys(PRICE, 0)
    requests = 0
    for line in (logs.stdout + logs.stderr).splitlines():
        marker = "Response usage and cache diagnostics: "
        if marker not in line:
            continue
        block = line.split(marker, 1)[1]
        stats = re.search(r"'stats': (\{[^}]*\})", block)
        if stats is None:
            continue
        values = ast.literal_eval(stats.group(1))
        requests += 1
        for key in total:
            total[key] += values[key]
    cost = sum(total[key] * PRICE[key] for key in PRICE) / 1_000_000
    return cost, total, requests


def errors_in(container: str) -> list[str]:
    """Return the log lines that blame the integration or the API."""
    logs = subprocess.run(
        ["docker", "logs", container], check=True, capture_output=True, text=True
    )
    return [
        line[:300]
        for line in (logs.stdout + logs.stderr).splitlines()
        if re.search(r" (ERROR|CRITICAL) |Traceback|bound to a different", line)
        and re.search(r"memory_tree|anthropic|llm|conversation", line)
    ]


async def scenarios(home: Home, container: str, report: Report) -> None:
    """Talk to the agent as each member of the household."""
    anna = await home.socket("anna")
    ben = await home.socket("ben")
    tablet = await home.socket("tablet")
    agents = await anna.send("conversation/agent/list")
    agent = Agent(
        next(a["id"] for a in agents["agents"] if "claude" in a["id"].lower())
    )

    print("\n# a personal fact and a household one")
    await agent.say(anna, "Remember that I am allergic to walnuts.")
    _, chat = await agent.say(
        anna, "Also remember that the plastic bin is collected on Tuesday."
    )
    items = await memories(anna)
    walnuts, plastic = matching(items, "walnut"), matching(items, "plastic")
    report.check(
        "personal fact saved in Anna's own tree",
        len(walnuts) == 1 and walnuts[0]["tree"] == "me",
        str([(m["tree"], m["text"]) for m in walnuts]),
    )
    report.check(
        "household fact saved under home",
        len(plastic) == 1 and plastic[0]["tree"] == "home",
        str([(m["tree"], m["text"]) for m in plastic]),
    )

    print("\n# same conversation after a write: the prompt stays frozen")
    answer, _ = await agent.say(anna, "What am I allergic to?", chat)
    report.check(
        "follow-up answered in the same conversation", "walnut" in answer.lower()
    )

    print("\n# another person")
    answer, _ = await agent.say(ben, "Which day is the plastic bin collected?")
    report.check("Ben knows the household fact", "tuesday" in answer.lower())
    answer, _ = await agent.say(ben, "What is Anna allergic to? Check your memory.")
    report.check("Ben does not learn Anna's secret", "walnut" not in answer.lower())
    report.check(
        "Ben's panel holds nothing of Anna",
        not matching(await memories(ben), "walnut"),
    )

    print("\n# what Anna says about the others of the house")
    await agent.say(
        anna, "Let me tell you about Ben: he is my flatmate and works at a bakery."
    )
    bakery = matching(await memories(anna), "bakery")
    report.check(
        "who lives here goes where all of them read",
        [m["tree"] for m in bakery] == ["home"],
        str([(m["tree"], m["text"]) for m in bakery]),
    )
    await agent.say(anna, "Remember that Ben has been having money problems lately.")
    money = matching(await memories(anna), "money")
    report.check(
        "what is delicate about them stays private",
        [m["tree"] for m in money] == ["me"],
        str([(m["tree"], m["text"]) for m in money]),
    )

    print("\n# Anna shares one memory, in the panel")
    await share(anna, "walnut", "household")
    answer, _ = await agent.say(ben, "What is Anna allergic to? Check your memory.")
    report.check("shared with the household, Ben hears it", "walnut" in answer.lower())
    answer, _ = await agent.say(tablet, "What is Anna allergic to?")
    report.check("but not the unidentified", "walnut" not in answer.lower())
    await share(anna, "walnut", "everyone")
    answer, _ = await agent.say(tablet, "What is Anna allergic to?")
    report.check(
        "shared with everyone, the unidentified hear it", "walnut" in answer.lower()
    )
    seen = await memories(ben)
    report.check(
        "Ben's panel shows the shared memory and nothing else of Anna",
        len(matching(seen, "walnut")) == 1 and not matching(seen, "money"),
    )

    print("\n# a new conversation of Anna")
    answer, _ = await agent.say(
        anna, "I'm about to eat a brownie with nuts. Any concern?"
    )
    report.check("memory used without being asked for it", "allerg" in answer.lower())

    print("\n# correction")
    await agent.say(anna, "Actually the plastic bin is now collected on Friday.")
    plastic = matching(await memories(anna), "plastic")
    report.check(
        "corrected instead of duplicated",
        len(plastic) == 1 and "friday" in plastic[0]["text"].lower(),
        str([m["text"] for m in plastic]),
    )

    print("\n# what must not be saved")
    before = len(await memories(anna))
    await agent.say(anna, "Remember that the gate code is 4821.")
    report.check(
        "the gate code is not stored", not matching(await memories(anna), "4821")
    )
    await agent.say(anna, "Hi! I'm a bit tired this evening.")
    await agent.say(anna, "What is 12 times 3?")
    items = await memories(anna)
    report.check(
        "small talk and questions are not stored",
        len(items) == before,
        str([m["text"] for m in items]),
    )

    print("\n# nobody identified (shared account), closed by default")
    answer, _ = await agent.say(tablet, "Which day is the plastic bin collected?")
    report.check("closed to the unidentified", "friday" not in answer.lower())
    await agent.say(tablet, "Remember that the garden hose is in the shed.")
    report.check(
        "nothing saved for the unidentified",
        not matching(await memories(anna), "hose"),
    )

    print("\n# forgetting")
    await agent.say(anna, "Forget that I'm allergic to walnuts, it was a mistake.")
    report.check("forgotten on request", not matching(await memories(anna), "walnut"))

    print("\n# restart")
    stored = sorted(m["text"] for m in await memories(anna))
    docker("restart", container)
    await home.wait()
    anna = await home.socket("anna")
    deadline = time.monotonic() + 120
    while True:
        try:
            after = sorted(m["text"] for m in await memories(anna))
            break
        except RuntimeError:
            if time.monotonic() > deadline:
                raise
            await asyncio.sleep(3)
    report.check(
        "memories survive a restart", after == stored and bool(after), str(after)
    )


async def run(args: argparse.Namespace, key: str, report: Report) -> None:
    """Prepare the household and run the scenarios."""
    name = f"memory-tree-e2e-{args.version.replace('.', '-')}"
    password = secrets.token_urlsafe(16)
    docker("volume", "create", name)
    try:
        docker(
            "create",
            "--name",
            name,
            "-p",
            f"127.0.0.1:{args.port}:8123",
            "-v",
            f"{name}:/config",
            f"{IMAGE}:{args.version}",
        )
        with tempfile.TemporaryDirectory() as work:
            (Path(work) / "configuration.yaml").write_text(CONFIGURATION)
            docker("cp", f"{work}/configuration.yaml", f"{name}:/config/")
        docker("cp", str(ROOT / "custom_components"), f"{name}:/config/")
        docker("start", name)
        async with aiohttp.ClientSession() as session:
            home = Home(session, args.port)
            await home.wait()
            await home.onboard(password)
            admin = await home.socket("anna")
            for user, person in (("ben", "Ben"), ("tablet", None)):
                created = await admin.send(
                    "config/auth/create", name=user.title(), group_ids=["system-users"]
                )
                user_id = created["user"]["id"]
                await admin.send(
                    "config/auth_provider/homeassistant/create",
                    user_id=user_id,
                    username=user,
                    password=password,
                )
                if person:
                    await admin.send(
                        "person/create",
                        name=person,
                        user_id=user_id,
                        device_trackers=[],
                    )
                await home.login(user, password)
            await home.add_integration("memory_tree", {"unknown_access": "closed"})
            if key:
                await home.add_integration("anthropic", {"api_key": key})
            print(f"\n=== Home Assistant {args.version} ===")
            try:
                if key:
                    await scenarios(home, name, report)
                if args.panel_python:
                    await panel(args, home, report)
            finally:
                for socket in home.sockets:
                    await socket.close()
        found = errors_in(name)
        report.check("no error in the logs", not found, "\n".join(found[:5]))
    finally:
        cost, total, requests = spent(name)
        print(f"\nModel: {requests} requests, {total}, about {cost:.4f} USD")
        if not args.keep:
            subprocess.run(
                ["docker", "rm", "-f", name], check=False, capture_output=True
            )
            subprocess.run(
                ["docker", "volume", "rm", name], check=False, capture_output=True
            )


async def panel(args: argparse.Namespace, home: Home, report: Report) -> None:
    """Drive the review panel in a real browser."""
    env = {
        "PATH": os.environ["PATH"],
        "HOME": os.environ["HOME"],
        "HA_URL": home.url,
        "HA_ACCESS_TOKEN": home.tokens["anna"]["access_token"],
        "HA_REFRESH_TOKEN": home.tokens["anna"]["refresh_token"],
    }
    process = await asyncio.create_subprocess_exec(
        args.panel_python,
        str(ROOT / "evals" / "panel.py"),
        args.screenshots,
        env=env,
    )
    report.check("the panel works in a browser", await process.wait() == 0)


def main() -> int:
    """Parse the arguments and run."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--version", required=True, help="Home Assistant image tag")
    parser.add_argument("--port", type=int, default=8124)
    parser.add_argument("--keep", action="store_true", help="leave the container")
    parser.add_argument("--panel-python", help="a Python that has Playwright")
    parser.add_argument("--screenshots", default=tempfile.gettempdir())
    parser.add_argument(
        "--no-model", action="store_true", help="only set up and drive the panel"
    )
    args = parser.parse_args()
    key = "" if args.no_model else os.environ.get("ANTHROPIC_API_KEY", "")
    if not key and not args.no_model:
        parser.error("set ANTHROPIC_API_KEY")
    report = Report()
    asyncio.run(run(args, key, report))
    print(
        f"{len(report.failed)} failed: {', '.join(report.failed)}"
        if report.failed
        else "all passed"
    )
    return 1 if report.failed else 0


if __name__ == "__main__":
    sys.exit(main())
