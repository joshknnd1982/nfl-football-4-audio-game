"""GitHub issue 22 (Dennisl123, 2026-11-24, on 1.0.7 with JAWS): "another example of the game crashing. Same problem as before." (nfl4 only, rule
0.13; the fix is issue 20's D-249 and issue 21's D-250, nothing of its own). This is inspired by Jim Kitchen.

FOUND (work\\i22_1208, his problem report and his franchise2 league.sav, week 6, the Giants): at 16:52 he took the latest rosters in the middle of
the week (F9, Franchise, get the latest rosters: signed 3, released 1, cut 1, squad released 1), after the week was prepared; at 17:00 "play game"
stopped the program in staff.fitted_styles -> injuries.lineup: "team 10 has nobody to play QB and no stand-in". On his league TWO computer teams had
an emptied group at once: team 10's quarterbacks (the starter out, the only other one doubtful, whom the staff rests) and team 13's (the Colts') running backs.
work\\i22_1208\\scripts\\mend22.py on his file: mode.mend_week made one stand-in for each, every lineup and fitted_styles then ran, a second mend made
nothing; his other franchises: franchise (week 1) nothing, franchise3 (issue 21's) one quarterback for team 1.

What is tested here, beside test_issue21_mend_week's one group of one team: two teams of the computer emptied at once, one of them by a doubtful
backup (a man who is on the roster and not fit), the exact call that stopped the game (staff.fitted_styles) before and after the mend, both staff
rules, the real GameRandom, and that a second opening makes and saves nothing.
"""
import random

import pytest

from drrig import SURNAMES, full_league
from nfl4.extras.franchise import injuries as I
from nfl4.extras.franchise import mode as M
from nfl4.extras.franchise import real_roster as RR
from nfl4.extras.franchise import staff, weekly
from nfl4.extras.franchise.league import SEASON, LeagueError
from nfl4.game.rnd import GameRandom

WEEK = 6
QB_TEAM, RB_TEAM, OWN = 10, 13, 23                               # as in his league: the Chargers' quarterbacks, the Colts' backs, he the Giants


class Store:
    def __init__(self, league):
        self.league, self.saves = league, 0

    def save(self):
        self.saves += 1
        return True


class G:
    def __init__(self):
        self.rnd = GameRandom(random.Random(22))


class P:
    def __init__(self, store):
        self.store, self.g = store, G()


def dennis_league():
    """Week 6 prepared, then the update of the report: team 10's starting quarterback out and its other quarterbacks doubtful (the staff rests a
    doubtful man), every back of team 13 out, and no stand-in for either group."""
    league = full_league(team=OWN)
    league.reserves_on = True
    league.stage, league.gtp = SEASON, WEEK
    league.prepared = [league.season, WEEK]
    quarterbacks = [p for p in RR.members(league, QB_TEAM) if p.pos == "QB"]
    assert len(quarterbacks) >= 2
    I.injure(league, quarterbacks[0].id, "IJA", 6, 0, WEEK - 2)                 # out
    for man in quarterbacks[1:]:
        I.injure(league, man.id, "IJA", 3, 0, WEEK - 2)                         # back in week 8: doubtful in week 6
        assert I.status(league, man.id, WEEK) == "doubtful"
    for man in [p for p in RR.members(league, RB_TEAM) if p.pos in ("RB", "HB", "FB")]:
        I.injure(league, man.id, "IJA", 6, 0, WEEK - 2)
    league.injuries["stand_ins"][:] = [row for row in league.injuries["stand_ins"]
                                       if (row[0], row[1]) not in ((QB_TEAM, "QB"), (RB_TEAM, "RB"))]
    return league


@pytest.fixture
def league(monkeypatch):
    monkeypatch.setattr(weekly, "surnames_of", lambda g: SURNAMES)
    return dennis_league()


def test_his_kickoff_stopped_the_game_before_the_mend(league):
    """1.0.7 stopped at staff.fitted_styles with "team 10 has nobody to play QB and no stand-in". Since D-252 no lineup stops the program: the
    place is played by a placeholder called "a stand-in" and a warning is logged, until the mend makes the week's stand-in."""
    del I.PLACEHOLDERS[:]
    staff.fitted_styles(league, WEEK)                            # the call of his traceback
    assert {(QB_TEAM, "QB"), (RB_TEAM, "RB")} <= {(team, position) for team, position, _week, _why in I.PLACEHOLDERS}
    for team, position in ((QB_TEAM, "QB"), (RB_TEAM, "RB")):
        for staff_rule in (True, False):
            table = I.lineup(league, team, WEEK, staff_rule)
            assert ((I.STAND_IN, position), "a stand-in", I.stand_in_rating(position)) in table
    del I.PLACEHOLDERS[:]


def test_the_mend_covers_both_teams_and_the_kickoff_runs(league):
    store = Store(league)
    p = P(store)
    made = M.mend_week(p, "menu")
    assert sorted(tuple(row[:2]) for row in made) == [(QB_TEAM, "QB"), (RB_TEAM, "RB")]
    assert all(row[2] and row[3] == I.stand_in_rating(row[1]) for row in made)
    assert store.saves == 1
    for team in range(1, 33):
        for staff_rule in (True, False):
            I.lineup(league, team, WEEK, staff_rule)              # no team is left without a man at any place
    assert staff.fitted_styles(league, WEEK) is not None     # (league.check() on his real file: mend22.py; the rig's league has no schedule)
    assert M.mend_week(p, "kickoff") == [] and store.saves == 1  # the next opening makes and saves nothing
