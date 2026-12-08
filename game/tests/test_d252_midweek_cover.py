"""A roster changed in the middle of a franchise week never stops the program (nfl4 only, rule 0.13; D-252). This is inspired by Jim Kitchen.

FOUND in the session for GitHub issue 23 (the owner: "fix any other crashing bugs and in-game bugs you find"), by work/i23_1208/midweek_probe.py:
issues 20 to 22 were one error, "team N has nobody to play X and no stand-in", reached after newer rosters were taken in the middle of a week. A
trade reaches the same state by another road: the family minimums count hurt men, so a team with three quarterbacks, two of them hurt, may trade
the third for a man of another position after the week's stand-ins were made; the next lineup of that team (the injury report, the depth chart,
the to-do list's deadline) then raised and the program closed. A trade that takes a computer team's last fit man does the same to that team.

What is tested: a lineup with nobody to play a place and no stand-in plays a placeholder called "a stand-in" at the stand-in rating, kept nowhere,
with no draw and a warning in the log (it never raises); mode.mend_league then makes the week's real stand-in, saves and logs; the Franchise menu
calls it when it opens and after every item, and the week's menu, the to-do list's deadline and the kick-off call it too; a whole season of a
league needs no placeholder.
"""
import pytest

from drrig import SURNAMES, full_league
from nfl4.data import debuglog
from nfl4.extras import nx_texts as X
from nfl4.extras.franchise import injuries as I
from nfl4.extras.franchise import mode as M
from nfl4.extras.franchise import real_roster as RR
from nfl4.extras.franchise import trades, weekly
from nfl4.extras.franchise.league import SEASON

WEEK = 7
MINE = 21
OTHER = 1
NAME = "a stand-in"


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
    def __init__(self, league):
        self.league = league
        self.saves = []

    def save(self):
        self.saves.append(1)
        return True


def men(league, team, pos):
    return [p for p in RR.members(league, team) if p.pos == pos]


def prepared_league():
    league = full_league(team=MINE)
    league.reserves_on = True
    league.stage, league.gtp = SEASON, WEEK
    league.prepared = [league.season, WEEK]
    return league


def third_quarterback_traded(team=MINE, partner=OTHER):
    """The week is prepared; `team` holds three quarterbacks (one came from team 30 earlier), two of them hurt; the fit one is traded to `partner`
    for a man of another position. Returns (the league, the trade's other man)."""
    league = prepared_league()
    extra = men(league, 30, "QB")[-1]
    RR.join(league, team, extra)
    RR.refresh_view(league, 30)
    quarterbacks = men(league, team, "QB")
    assert len(quarterbacks) == 3
    for man in quarterbacks[1:]:
        I.injure(league, man.id, "IJA", 6, 0, WEEK - 1)
    league.injuries["stand_ins"][:] = [row for row in league.injuries["stand_ins"] if row[:2] != [team, "QB"]]
    for staff in (True, False):
        assert all(entry[1] != NAME for entry in I.lineup(league, team, WEEK, staff))       # the fit quarterback plays: nothing is missing
    for position in ("WR", "CB", "LB", "S"):
        for theirs in men(league, partner, position):
            trade = trades.Trade(team, partner, quarterbacks[0].id, theirs.id, (), ())
            if trades.problems(league, trade, WEEK) is None:                              # the game's own check lets the trade through
                trades.execute(league, trade, WEEK, 0)
                return league, theirs
    raise AssertionError("no trade was allowed")


@pytest.fixture
def events(monkeypatch):
    seen = []
    real = debuglog.event

    def record(component, name, *args, **fields):
        seen.append((component, name, fields))
        return real(component, name, *args, **fields)
    monkeypatch.setattr(debuglog, "event", record)
    monkeypatch.setattr(weekly, "surnames_of", lambda g: SURNAMES)
    del I.PLACEHOLDERS[:]
    yield seen
    del I.PLACEHOLDERS[:]


def test_the_text_of_the_placeholder():
    assert X.text("NXI-66") == NAME


@pytest.mark.parametrize("team,partner", [(MINE, OTHER), (OTHER, MINE)])
def test_a_trade_of_a_teams_last_fit_quarterback_no_longer_stops_the_next_lineup(events, team, partner):
    """The player's own team, and a computer team whose last fit quarterback the player takes."""
    league, _theirs = third_quarterback_traded(team, partner)
    before = league.to_json()
    for staff in (True, False):
        table = I.lineup(league, team, WEEK, staff)                          # 1.0.8 raised LeagueError here and the program closed
        assert ((I.STAND_IN, "QB"), NAME, I.stand_in_rating("QB")) in table
    assert league.to_json() == before                                        # kept nowhere, no draw
    logged = [f for c, n, f in events if (c, n) == ("franchise", "lineup_placeholder")]
    assert logged and logged[0]["team"] == team and logged[0]["position"] == "QB" and logged[0]["why"] == "no stand-in"
    assert (team, "QB", WEEK, "no stand-in") in I.PLACEHOLDERS


def test_the_mend_then_makes_the_weeks_real_stand_in_saves_and_logs(events):
    league, _theirs = third_quarterback_traded()
    store, g = Store(league), G()
    made = M.mend_league(g, store, "franchise menu")
    assert [row[:2] for row in made] == [[MINE, "QB"]] and made[0][2] and made[0][2] != NAME and made[0] in league.injuries["stand_ins"]
    assert store.saves == [1] and g.rnd.sizes
    logged = [f for c, n, f in events if (c, n) == ("franchise", "stand_ins_mended")]
    assert logged and logged[0]["why"] == "franchise menu" and logged[0]["rows"][0][:2] == [MINE, "QB"]
    del I.PLACEHOLDERS[:]
    for staff in (True, False):
        table = I.lineup(league, MINE, WEEK, staff)
        assert ((I.STAND_IN, "QB"), made[0][2], I.stand_in_rating("QB")) in table
    assert I.PLACEHOLDERS == []                                              # no placeholder once the stand-in is there
    assert M.mend_league(g, store, "franchise menu") == [] and store.saves == [1]     # once


def test_a_whole_league_is_not_touched_by_the_mend(events):
    league = prepared_league()
    store, g = Store(league), G()
    before = league.to_json()
    assert M.mend_league(g, store, "franchise menu opened") == []
    assert league.to_json() == before and store.saves == [] and g.rnd.sizes == [] and I.PLACEHOLDERS == []
    assert M.mend_league(g, Store(None), "franchise menu") == []             # no league loaded


def test_the_weeks_menu_the_deadline_and_the_kickoff_call_the_mend(monkeypatch):
    whys = []
    monkeypatch.setattr(M, "mend_week", lambda p, why: whys.append(why) or [])
    monkeypatch.setattr(weekly, "before_menu", lambda p: whys.append("(the week's news)"))
    monkeypatch.setattr(weekly, "before_game", lambda p: whys.append("(the deadline)"))
    from nfl4.extras.franchise import rosters_flow
    monkeypatch.setattr(rosters_flow, "at_opening", lambda p: None)
    season = M.FranchiseSeason.__new__(M.FranchiseSeason)
    season.p = type("P", (), {"store": Store(None)})()
    season.before_menu()
    season.before_game()
    assert whys == ["menu", "(the week's news)", "after the week's news", "before the game", "(the deadline)"]


def test_the_franchise_menu_mends_when_it_opens_and_after_an_item(tmp_path, monkeypatch):
    from frrig import COACH_AND_TEAM, F9, WANT_FRANCHISE, franchise_rig, quit_policy, run_until
    from programrig import DOWN, ENTER
    whys = []
    real = M.mend_league

    def spy(g, store, why):
        whys.append(why)
        return real(g, store, why)
    monkeypatch.setattr(M, "mend_league", spy)
    keys = WANT_FRANCHISE + COACH_AND_TEAM + [F9] + [DOWN] * 4 + [ENTER] + [DOWN] * 3 + [ENTER]      # F9, Franchise, your depth chart
    run_until(franchise_rig(tmp_path, keys, policy=quit_policy))
    assert "franchise menu opened" in whys
    assert "franchise menu" in whys[whys.index("franchise menu opened") + 1:]              # after the item that was opened


def test_a_season_played_by_the_engine_needs_no_placeholder(tmp_path):
    """The weeks' own draws make every stand-in a lineup needs: the placeholder is only for a roster changed in the middle of a week."""
    from frrig import COACH_AND_TEAM, WANT_FRANCHISE, enter_until, franchise_rig, run_until
    del I.PLACEHOLDERS[:]
    rig = franchise_rig(tmp_path, WANT_FRANCHISE + COACH_AND_TEAM, policy=enter_until(lambda: rig.game.season.gtp == 6))
    run_until(rig)
    assert rig.game.season.gtp == 6 and I.PLACEHOLDERS == []
