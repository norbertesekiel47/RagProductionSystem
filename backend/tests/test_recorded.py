"""Recorded answers, for the demo without an API key: played back as they were, and only to their owner."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from app.agent.answer import Answer
from app.agent.events import Event
from app.agent.graph import Context, run_agent
from app.agent.tools import Toolbox
from app.retrieval.search import load
from app.runs import recorded
from app.runs.answer import SPENT
from tests.fakes import NOTHING_FOUND, ScriptedModel, cites, searches
from tests.leaks import leaks
from tests.world import PEOPLE, World, ask

QUESTION = "How much leave do I get?"
Install = Callable[..., None]


@pytest.fixture
def install(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[Install]:
    """Puts recordings where the app looks for them, going through the file format."""

    def write(*recordings: dict[str, Any]) -> None:
        (tmp_path / "recorded.json").write_text(json.dumps(recordings))
        recorded._recordings.cache_clear()

    monkeypatch.setattr(recorded, "PATH", tmp_path / "recorded.json")
    recorded._recordings.cache_clear()
    yield write
    recorded._recordings.cache_clear()


async def record(world: World, person: str = "new_hire") -> dict[str, Any]:
    model = ScriptedModel(searches("annual leave"), cites("You get 25 days.", "25 days of paid annual leave"))
    toolbox = Toolbox(PEOPLE[person], world.database, world.embedder)
    out = [item async for item in run_agent(Context(QUESTION, toolbox, model))]
    events, answer = [item for item in out if isinstance(item, Event)], out[-1]
    assert isinstance(answer, Answer)
    return recorded.capture(person, QUESTION, "agent", events, answer) | {"suggested": True}


async def test_a_recording_plays_back_the_same_steps_and_answer_and_says_it_is_one(
    small: World, install: Install
) -> None:
    install(await record(small))
    async with small.client("new_hire") as client:
        assert (await client.get("/api/suggested")).json() == {"questions": [QUESTION], "contrast": None}
        events = await ask(client, "how much LEAVE do i get")
        assert events[0][1]["recorded"] is True
        assert [data["name"] for name, data in events if name == "step_done"] == [
            "decide",
            "search",
            "decide",
            "verify",
        ]
        assert (events[-1][1]["status"], events[-1][1]["text"]) == ("verified", "You get 25 days.")
        saved = (await client.get(f"/api/runs/{events[-1][1]['run_id']}")).json()
    assert saved["recorded"] is True
    assert small.sql("SELECT count(*) FROM spend") == [(0,)], "playing it back costs nothing"


async def test_a_recording_holds_no_passages(small: World) -> None:
    recording = await record(small)
    steps = json.dumps(recording["steps"])
    assert recording["steps"][1]["chunk_ids"]
    assert "25 days" not in steps


async def test_a_recording_belongs_to_the_person_it_was_made_for(small: World, install: Install) -> None:
    install(await record(small))
    async with small.client("support_engineer") as client:
        assert (await client.get("/api/suggested")).json() == {"questions": [], "contrast": None}
        assert (await ask(client, QUESTION))[0][1]["recorded"] is False


async def test_a_question_that_two_people_get_different_answers_to_is_offered(small: World, install: Install) -> None:
    mine = await record(small)
    theirs = mine | {"user_id": "finance_analyst", "answer": mine["answer"] | {"status": "not_found"}}
    install(mine, theirs | {"suggested": False})
    async with small.client("new_hire") as client:
        assert (await client.get("/api/suggested")).json()["contrast"] == {
            "question": QUESTION,
            "other": "finance_analyst",
        }
    install(mine, mine | {"user_id": "finance_analyst"})
    async with small.client("new_hire") as client:
        assert (await client.get("/api/suggested")).json()["contrast"] is None, "both got the same answer"


@pytest.mark.parametrize("person", PEOPLE)
def test_the_recordings_that_ship_have_such_a_question_for_everyone(person: str) -> None:
    assert recorded.contrast(person) is not None


async def test_with_an_api_key_the_question_is_really_asked(small: World, install: Install) -> None:
    install(await record(small))
    model = ScriptedModel(NOTHING_FOUND)
    async with small.client("new_hire", model) as client:
        assert (await ask(client, QUESTION))[0][1]["recorded"] is False
    assert model.decisions


async def test_with_the_budget_spent_a_recording_is_played_and_the_model_is_not_asked(
    small: World, install: Install
) -> None:
    install(await record(small))
    small.sql("INSERT INTO spend (day, spent_usd) VALUES (current_date, 4.995)")  # of 5 dollars, half a cent is left
    model = ScriptedModel()
    async with small.client("new_hire", model) as client:
        events = await ask(client, QUESTION)
    assert events[0][1]["recorded"] is True
    assert events[-1][1]["text"] == "You get 25 days."
    assert model.decisions == []


async def test_with_the_budget_spent_and_no_recording_the_search_results_are_shown(
    small: World, install: Install
) -> None:
    small.sql("INSERT INTO spend (day, spent_usd) VALUES (current_date, 4.995)")
    model = ScriptedModel()
    async with small.client("new_hire", model) as client:
        events = await ask(client, QUESTION)
    assert [name for name, _ in events] == ["run", "step_done", "answer"]
    assert events[1][1]["hits"]
    assert (events[-1][1]["status"], events[-1][1]["notes"]) == ("search_only", [SPENT])
    assert model.decisions == []


async def test_a_recording_whose_page_is_now_closed_gives_what_a_live_run_would(small: World, install: Install) -> None:
    install(await record(small))
    small.sql("UPDATE documents SET groups = '{finance}' WHERE source = 'leave'")
    async with small.client("new_hire") as client:
        events = await ask(client, QUESTION)
    assert [name for name, _ in events] == ["run", "answer"]
    assert events[-1][1]["status"] == "not_found"
    assert "25" not in json.dumps(events[-1][1]["sentences"])


async def test_with_no_recordings_file_there_are_none(small: World, install: Install) -> None:
    async with small.client("new_hire") as client:
        assert (await client.get("/api/suggested")).json() == {"questions": [], "contrast": None}


async def test_the_recordings_that_ship_hold_only_what_their_person_may_read(corpus: World) -> None:
    """Also catches a recording that went stale: if its passages are gone, it would play back as not found."""
    if not recorded.PATH.exists():
        pytest.skip("nothing has been recorded yet")
    for recording in json.loads(recorded.PATH.read_text()):
        person = recording["user_id"]
        needed = {item for step in recording["steps"] for item in step["chunk_ids"]}
        async with corpus.database.reading_as(PEOPLE[person]) as connection:
            assert needed == (await load(connection, list(needed))).keys(), (person, recording["question"])
        assert leaks(person, recording) == [], (person, recording["question"])
