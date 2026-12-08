"""GitHub issue 21 (Dennisl123, 2026-11-24, on 1.0.7 with JAWS): "after updating rosters can't continue franchise": "1 I updated the rosters minus my
team. 2 I signed two players to the practice squad. 3 I tried to play the game. It didn't work." (nfl4 only, rule 0.13; D-250). This is inspired by
Jim Kitchen.

FOUND (work\\i21_1208, his problem report and his franchise3 league.sav, week 7, the Cowboys): the update, taken after week 7 was prepared, released
the Bengals' third quarterback (signed by their staff while Burrow and Flacco are hurt); the week's stand-ins had been made before, so the kick-off
stopped the program: "team 1 has nobody to play QB and no stand-in" (injuries.substitute through staff.fitted_styles). Issue 20 (D-249) now makes the
stand-in when the rosters are taken; his league was saved so by 1.0.7 and needs mending when it is opened.

What is tested: mode.mend_week gives a prepared week's emptied group its stand-in, saves the league and logs it; it draws and saves nothing for a whole
league or a week not yet prepared; the week's menu and the kick-off both call it, the kick-off before any lineup is made.
"""
import pytest

from drrig import SURNAMES, full_league
from nfl4.data import debuglog
from nfl4.extras.franchise import injuries as I
from nfl4.extras.franchise import mode as M
from nfl4.extras.franchise import real_roster as RR
from nfl4.extras.franchise import rosters_flow, weekly
from nfl4.extras.franchise.league import SEASON, LeagueError

TEAM = 1


class FakeRnd:
    def __init__(self):
        self.sizes = []

    def below(self, n):
        self.sizes.append(n)
        return 0

    def __call__(self, n):
        return self.below(n) + 1

    def redraw(self, draw, ok, scan, what):
        value = draw()
        return value if ok(value) else scan()


class G:
    def __init__(self):
        self.rnd = FakeRnd()


class Store:
    """The franchise store as mend_week uses it: the league, and save() counted."""

    def __init__(self, league):
        self.league = league
        self.saves = []

    def save(self):
        self.saves.append(1)
        return True


class P:
    def __init__(self, store):
        self.store = store
        self.g = G()


def broken_league(week=7, prepared=True):
    """The state of the report: a week prepared (its stand-ins made), then every quarterback of TEAM hurt and none to stand in for them."""
    league = full_league(team=21)
    league.reserves_on = True
    league.stage, league.gtp = SEASON, week
    if prepared:
        league.prepared = [league.season, week]
    for man in [p for p in RR.members(league, TEAM) if p.pos == "QB"]:
        I.injure(league, man.id, "IJA", 6, 0, week - 2)
    league.injuries["stand_ins"][:] = [row for row in league.injuries["stand_ins"] if row[:2] != [TEAM, "QB"]]
    table = I.lineup(league, TEAM, week, True)                   # the kick-off of the report: 1.0.7 stopped here
    assert ((I.STAND_IN, "QB"), "a stand-in", I.stand_in_rating("QB")) in table      # D-252: a placeholder until the mend makes the stand-in
    return league


@pytest.fixture
def events(monkeypatch):
    seen = []
    real = debuglog.event

    def record(component, name, *args, **fields):
        seen.append((component, name, fields))
        return real(component, name, *args, **fields)
    monkeypatch.setattr(debuglog, "event", record)
    monkeypatch.setattr(weekly, "surnames_of", lambda g: SURNAMES)
    return seen


def test_a_prepared_week_with_an_emptied_group_gets_its_stand_in_saved_and_logged(events, monkeypatch):
    league = broken_league()
    store = Store(league)
    saves = store.saves
    p = P(store)
    made = M.mend_week(p, "menu")
    assert [row[:2] for row in made] == [[TEAM, "QB"]] and made[0][3] == I.stand_in_rating("QB")
    assert made[0] in league.injuries["stand_ins"] and p.g.rnd.sizes            # a made-up man, drawn like the week's own
    for staff in (True, False):
        table = I.lineup(league, TEAM, 7, staff)
        assert any(entry[0] == (I.STAND_IN, "QB") for entry in table)
    assert saves == [1]
    logged = [f for c, n, f in events if (c, n) == ("franchise", "stand_ins_mended")]
    assert logged and logged[0]["week"] == 7 and logged[0]["why"] == "menu" and logged[0]["rows"][0][:2] == [TEAM, "QB"]
    assert M.mend_week(p, "kickoff") == []                       # mended once


def test_a_whole_league_draws_and_saves_nothing(events, monkeypatch):
    league = full_league(team=21)
    league.stage, league.gtp = SEASON, 3
    league.prepared = [league.season, 3]
    store = Store(league)
    saves = store.saves
    p = P(store)
    before = league.to_json()
    assert M.mend_week(p, "menu") == []
    assert p.g.rnd.sizes == [] and saves == [] and league.to_json() == before
    assert not [n for c, n, f in events if n == "stand_ins_mended"]


def test_a_week_not_yet_prepared_is_left_to_its_settle(events, monkeypatch):
    league = broken_league(prepared=False)
    store = Store(league)
    saves = store.saves
    p = P(store)
    assert M.mend_week(p, "menu") == [] and p.g.rnd.sizes == [] and saves == []


def test_the_weeks_menu_and_the_kickoff_call_the_mend_first(monkeypatch):
    calls = []

    class Stop(Exception):
        pass

    def mend(p, why):
        calls.append(why)
        if why == "kickoff":
            raise Stop                                           # the kick-off mends before any lineup is made
        return []
    monkeypatch.setattr(M, "mend_week", mend)
    monkeypatch.setattr(rosters_flow, "at_opening", lambda p: calls.append("opening"))
    monkeypatch.setattr(weekly, "before_menu", lambda p: calls.append("week"))
    league = broken_league()
    store = Store(league)
    mode = M.FranchiseSeason.__new__(M.FranchiseSeason)
    mode.p = P(store)
    mode.before_menu()
    assert calls == ["opening", "menu", "week", "after the week's news"]                  # after a newer roster offer (which mends by itself, D-249), before the week's news
    with pytest.raises(Stop):
        mode.game_arguments()
    assert calls[-1] == "kickoff"
