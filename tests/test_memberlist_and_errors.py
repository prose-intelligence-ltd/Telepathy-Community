"""Memberlist completeness and visible failure handling (tool-tiro#1839, #1842).

The Telegram client is faked throughout: no test opens a network connection.
"""

import asyncio
from types import SimpleNamespace

import pandas as pd
import pytest
from telethon.errors import FloodWaitError

from src.telepathy import telepathy as tp
from src.telepathy.telepathy import Group_Chat_Analisys, Telepathy_cli


def run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


def make_user(i):
    return SimpleNamespace(
        username=f"user{i}",
        first_name=f"First{i}",
        last_name=f"Last{i}",
        phone=None,
        id=1000 + i,
    )


class FakeClient:
    def __init__(self, participants=(), entity_effects=()):
        self.participants = list(participants)
        self.entity_effects = list(entity_effects)
        self.entity_calls = 0

    async def get_participants(self, target, limit=None):
        return self.participants

    async def get_entity(self, ident):
        self.entity_calls += 1
        effect = self.entity_effects.pop(0)
        if isinstance(effect, BaseException):
            raise effect
        return effect


def make_group(client):
    group = Group_Chat_Analisys.__new__(Group_Chat_Analisys)
    group.client = client
    group._target = "@test"
    group._total_participants = 0
    group.json_check = False
    return group


@pytest.fixture
def no_sleep(monkeypatch):
    slept = []

    async def fake_sleep(seconds):
        slept.append(seconds)

    monkeypatch.setattr(tp.asyncio, "sleep", fake_sleep)
    return slept


# --- #1839: the memberlist is not one member short ---------------------------


@pytest.mark.parametrize("n", [1, 2, 7])
def test_memberlist_has_one_row_per_participant(n):
    group = make_group(FakeClient([make_user(i) for i in range(n)]))
    df, participants = run(group.looking_for_members("@test"))
    assert len(participants) == n
    assert len(df) == n
    assert df["User ID"].tolist() == [1000 + i for i in range(n)]


def test_empty_group_gives_empty_dataframe_not_none():
    group = make_group(FakeClient([]))
    df, _ = run(group.looking_for_members("@test"))
    assert isinstance(df, pd.DataFrame)
    assert len(df) == 0


def test_memberlist_file_has_every_member(tmp_path):
    group = make_group(FakeClient([make_user(i) for i in range(5)]))
    group.memberlist_filename = str(tmp_path / "members.csv")
    run(group.retrieve_memberlist())
    assert len(pd.read_csv(group.memberlist_filename, sep=";")) == 5


def test_empty_group_still_writes_a_file(tmp_path):
    group = make_group(FakeClient([]))
    group.memberlist_filename = str(tmp_path / "members.csv")
    run(group.retrieve_memberlist())
    assert (tmp_path / "members.csv").exists()


def test_member_limit_hit_reports_partial(tmp_path):
    group = make_group(FakeClient([make_user(i) for i in range(5000)]))
    group.memberlist_filename = str(tmp_path / "members.csv")
    run(group.retrieve_memberlist())
    assert group.truncated is True
    assert group.report_partial() is True


# --- #1842: flood-waits are handled, errors are counted ----------------------


def test_flood_wait_in_entity_lookup_sleeps_and_retries(no_sleep):
    entity = SimpleNamespace(username="x")
    client = FakeClient(entity_effects=[FloodWaitError(request=None, capture=61), entity])
    group = make_group(client)
    found, target = run(group.retrieve_entity("@test"))
    assert found is entity
    assert no_sleep and no_sleep[0] >= 61
    assert group.flood_wait_count == 1


def test_keyboard_interrupt_is_not_swallowed():
    group = make_group(FakeClient(entity_effects=[KeyboardInterrupt()]))
    with pytest.raises(KeyboardInterrupt):
        run(group.retrieve_entity("@test"))


def test_failed_entity_lookup_keeps_the_reason():
    boom = ValueError("no such channel")
    group = make_group(FakeClient(entity_effects=[boom] * 4))
    found, target = run(group.retrieve_entity("@nothing"))
    assert found is None
    assert group.entity_error is boom


def test_report_partial_is_quiet_when_complete(capsys):
    group = make_group(FakeClient())
    assert group.report_partial() is False
    assert "PARTIAL" not in capsys.readouterr().out


def test_report_partial_names_what_was_dropped(capsys):
    group = make_group(FakeClient())
    group.dropped_count = 3
    group.flood_wait_count = 2
    assert group.report_partial() is True
    out = capsys.readouterr().out
    assert "PARTIAL" in out and "3" in out and "2" in out


def test_location_unparseable_peers_are_counted_not_faked(tmp_path, capsys, monkeypatch):
    good = SimpleNamespace(peer=SimpleNamespace(user_id=5), distance=500)
    no_peer = SimpleNamespace(distance=1000)
    broken = SimpleNamespace(peer=SimpleNamespace(), distance=2000)
    result = SimpleNamespace(updates=[SimpleNamespace(peers=[good, no_peer, broken])], users=[])

    class LocClient:
        async def __call__(self, request):
            return result

        async def get_entity(self, ident):
            raise ValueError("stop after parsing")

    cli = Telepathy_cli.__new__(Telepathy_cli)
    cli.client = LocClient()
    cli.filetime = cli.filetime_clean = "t"
    cli.telepathy_file = str(tmp_path)
    cli.config_p = {"telepathy": {"location": "loc"}}
    monkeypatch.setattr(cli, "create_path", lambda p: str(tmp_path) + "/", raising=False)
    with pytest.raises(ValueError):
        run(cli.analyze_location("51.5,-0.1"))
    out = capsys.readouterr().out
    assert "PARTIAL" in out and "2" in out
