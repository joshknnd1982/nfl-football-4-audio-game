"""GitHub issue 20 (Dennisl123, 2026-11-20, on 1.0.7 with JAWS): "I was attempting to advance to the next week. It said new real rosters were
available. I said yes to update. at that point it crashed." (nfl4 only, rule 0.13; D-249). This is inspired by Jim Kitchen.

FOUND (work\\i20_1208, his problem report and his franchise2 league.sav): the update took two running backs off team 2 (one of them the only one fit
in week 4); the week's first pass then looked at week 4 again for the morale and the games played (people.played_ids) and the lineup found nobody to
play running back and no stand-in (the week's stand-ins were made before the update): "team 2 has nobody to play RB and no stand-in", at every start
of that franchise. Teams 14 (RB) and 16 (QB) of his league were the same.

What is tested: a week looked at again with a group nobody can play is counted with a nameless placeholder, logged, with no error and no change to
the league; the week's first pass (morale, games played, injuries and the next week's stand-ins) runs through; a group the update empties in the
middle of a prepared week gets its stand-in at once (injuries.cover_missing, rosters_flow.cover_week), drawn only when one is needed.
"""
import pytest

import test_rosters_update_sr6 as SR
from drrig import SURNAMES, full_league
from nfl4.data import debuglog
from nfl4.extras import nx_texts as X
from nfl4.extras.franchise import data as D
from nfl4.extras.franchise import injuries as I
from nfl4.extras.franchise import people, weekly, workload
from nfl4.extras.franchise import real_roster as RR
from nfl4.extras.franchise import roster_update as RU
from nfl4.extras.franchise import rosters_flow as F
from nfl4.extras.franchise.league import SEASON, LeagueError, team_ref

TEAM = 1


class FakeRnd:
    """Draws `default` (or the last number) for every draw and counts them."""

    def __init__(self, default=None):
        self.default = default
        self.sizes = []

    def below(self, n):
        self.sizes.append(n)
        return n - 1 if self.default is None else min(self.default, n - 1)

    def __call__(self, n):
        return self.below(n) + 1

    def redraw(self, draw, ok, scan, what):
        value = draw()
        return value if ok(value) else scan()


def season_league(week):
    league = full_league(team=5)
    league.reserves_on = True
    league.stage, league.gtp = SEASON, week
    division, place = team_ref(3)
    league.schedule = [[division, place, 1] for _ in range(league.regular_weeks)]      # a test's schedule (the whole-file check needs one)
    for team in range(D.TEAMS):                                 # and records of the weeks played (every game a win: the check counts games only)
        league.records[2 * team], league.records[2 * team + 1] = league.team_games_before(team + 1, week), 0
    return league


def hurt_all(league, team, position, week):
    """Every man of the team's position family (its places and its bench) hurt in the game of `week`, out for five games."""
    men = [p for p in RR.members(league, team) if p.pos == position]
    assert men
    for man in men:
        I.injure(league, man.id, "IJA", 5, 0, week)
    return men


@pytest.fixture
def events(monkeypatch):
    seen = []
    real = debuglog.event

    def record(component, name, *args, **fields):
        seen.append((component, name, fields))
        return real(component, name, *args, **fields)
    monkeypatch.setattr(debuglog, "event", record)
    return seen


def test_a_week_looked_at_again_with_nobody_to_play_counts_a_placeholder_and_logs_it(events):
    league = season_league(3)
    hurt_all(league, TEAM, "QB", 1)
    table = I.lineup(league, TEAM, 2, True, hurt_before=2)      # the state of the report: no stand-in for week 2 (taken away after it was made)
    assert ((I.STAND_IN, "QB"), "a stand-in", I.stand_in_rating("QB")) in table      # 1.0.7 stopped here; D-252: a placeholder plays the place
    events.clear()
    before = league.to_json()
    for staff in (True, False):
        played = people.played_ids(league, TEAM, 2, staff)
        assert not played & {p.id for p in RR.members(league, TEAM) if p.pos == "QB"}
        assert played                                           # the rest of the team played its own places
    assert league.to_json() == before                           # the placeholder is kept nowhere and draws nothing
    logged = [f for c, n, f in events if (c, n) == ("franchise", "lineup_placeholder")]
    assert logged and logged[0]["team"] == TEAM and logged[0]["position"] == "QB" and logged[0]["week"] == 2 and logged[0]["why"] == "played_ids"


def test_the_weeks_first_pass_runs_through_and_the_next_week_gets_its_stand_in():
    league = season_league(3)
    hurt_all(league, TEAM, "RB", 1)
    results = [[0, 2, TEAM, 2, 21, 7]]                          # week 2: the team beat team 2
    people.after_week(league, 2, results, False)                # the morale (the crash of the report)
    workload.count_games(league, 2, False)                      # the games played (the same lineup)
    done = I.after_games(league, 2, FakeRnd(9999), SURNAMES)    # the week's injury draws, then settle(3): the stand-in
    assert [TEAM, "RB"] in [row[:2] for row in done.stand_ins]
    table = I.lineup(league, TEAM, 3, False, hurt_before=3)
    assert any(entry[0] == (I.STAND_IN, "RB") for entry in table)
    league.check()


def test_cover_missing_makes_only_the_stand_ins_a_group_needs():
    league = season_league(2)
    league.prepared = [league.season, 2]

    def never():
        raise AssertionError("no group needs a stand-in: nothing is drawn")
    assert I.cover_missing(league, 2, never) == []
    hurt_all(league, TEAM, "QB", 1)
    rnd = FakeRnd(0)
    made = I.cover_missing(league, 2, lambda: (rnd, SURNAMES))
    assert [row[:2] for row in made] == [[TEAM, "QB"]] and made[0][3] == I.stand_in_rating("QB") and made[0] in league.injuries["stand_ins"]
    assert I.cover_missing(league, 2, never) == []              # made once
    I.lineup(league, TEAM, 2, False)
    league.check()


def test_an_update_in_the_middle_of_a_prepared_week_gives_an_emptied_group_its_stand_in(tmp_path, monkeypatch, events):
    monkeypatch.setattr(F, "folder_of", lambda g: str(tmp_path))
    league = season_league(4)
    league.prepared = [league.season, 4]
    real, *_ = SR.newer_rosters(league)
    men = [p for p in RR.members(league, TEAM) if p.pos == "QB"]
    for man in men[1:]:
        I.injure(league, man.id, "IJA", 5, 0, 3)                # every quarterback but one hurt in week 3
    last = men[0]

    def update(lg, rl, known=frozenset(), own_too=False):       # the file has the one fit quarterback nowhere: released
        RU._release(lg, lg.players[last.id])
        RR.refresh_all(lg)                                       # the charts made again, as the update does at its end
        return {"n": 1}
    monkeypatch.setattr(RU, "update", update)
    monkeypatch.setattr(weekly, "surnames_of", lambda g: SURNAMES)
    game = SR.Game(real=real)
    game.rnd = FakeRnd(0)
    store = SR.store_of(league)
    text = F.offer(game, None, None, store, ask=lambda q, items: 1)
    assert text == X.text("NXZ-U17", label=SR.NEW_SPOKEN, n=1)
    league = store.league
    assert [TEAM, "QB"] in [row[:2] for row in league.injuries["stand_ins"]]
    for team in range(1, D.TEAMS + 1):                          # every lineup of the week, as the computer's games and the staff read them
        I.lineup(league, team, 4, True, hurt_before=4)
        I.lineup(league, team, 4, False)
    people.week_sums(league, 4)
    assert any(n == "stand_ins_after_update" and f["rows"] == [[TEAM, "QB"]] for c, n, f in events if c == "rosters")


def test_an_update_before_the_weeks_first_pass_draws_nothing_and_leaves_the_stand_ins_to_settle(tmp_path, monkeypatch):
    monkeypatch.setattr(F, "folder_of", lambda g: str(tmp_path))
    league = season_league(4)
    league.prepared = [league.season, 3]                        # the case of the report: week 4 is not prepared yet
    real, *_ = SR.newer_rosters(league)
    hurt_all(league, TEAM, "QB", 3)
    monkeypatch.setattr(RU, "update", lambda lg, rl, known=frozenset(), own_too=False: {"n": 0})
    game = SR.Game(real=real)
    game.rnd = FakeRnd(0)
    store = SR.store_of(league)
    F.offer(game, None, None, store, ask=lambda q, items: 1)
    assert game.rnd.sizes == [] and [TEAM, "QB"] not in [row[:2] for row in store.league.injuries["stand_ins"]]
