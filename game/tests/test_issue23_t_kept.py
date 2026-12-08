"""GitHub issue 23: a T pressed during a play calls the time out when the play ends, everywhere (nfl4 only, rule 0.13; owner rules 0.22 and
0.42 as amended on 2026-12-08; D-251). This is inspired by Jim Kitchen.

The tester (Dennisl123, issue 23, 2026-12-08): "Before we changed it if the timeout wasn't called in time before the current play seconds
didn't disappear from the clock after that play was over. is that how it is in the nfl? if so restore it to previous behavior." It is: the
referee declares a charged time out while the ball is dead, on the request (NFL 4-5-1), so a coach who asks during the play has it the moment
the play ends and the clock stops there. D-233 (1.0.3) had stopped keeping such a T outside the last two minutes of a half (D-242) and of
overtime (D-243), and the seconds before the next snap ran. Restored: in every quarter and in every overtime period a T pressed while the
ball is live is kept, nothing is said during the play, and the time out is called before the play's runoff is drawn. The sentences NXT-15
and NXT-17 are no longer said; the run-out question says NXT-18 everywhere. The limits stay: none left or one already called in this
dead-ball period is refused in one sentence, and then the clock runs as without the key.
"""
from pathlib import Path

import pytest
from nflrig import nfl_engine_rig
from randsources import ScriptedRandom

from nfl4.data import debuglog
from nfl4.extras import nx_texts as X
from nfl4.game.rules import TIMEOUT_GRANTED, TIMEOUT_KEPT

ENTER, T_KEY = 13, 84
START = dict(wisoff=1, defense=2, half=2, yard_line=30, down=1, to_go=10, quarter=1)
OUT = " time out called by the Bengals. "
NEVER = (X.text("NXT-15"), X.text("NXT-17"))        # D-233's sentences, never said since D-251
# (quarter, seconds left, period, play-offs): every quarter early and late, and overtime's periods with and without a two-minute warning
MOMENTS = [(1, 900, 1, False), (1, 60, 1, False), (2, 500, 2, False), (2, 121, 2, False), (2, 120, 2, False), (3, 30, 3, False),
           (4, 500, 4, False), (4, 45, 4, False), (4, 1, 4, False), (5, 500, 5, False), (5, 121, 5, False), (5, 60, 5, False),
           (5, 60, 5, True), (5, 90, 6, True), (5, 90, 7, True)]


def scene(tmp_path, answers=(), extras=None, **state):
    fields = dict(START)
    fields.update(state)
    base = dict(left=500, pending=0, running=False)
    base.update(extras or {})
    return nfl_engine_rig(tmp_path, answers=answers, extras=base, **fields)


def texts(rig):
    return [t for t, _, _ in rig.said]


def used(rig):
    return list(rig.engine.s.extras.used)


def end_of_play(tmp_path, quarter, left, period=None, postseason=False, press=True, seed=7, **more):
    """A running play of the player's offense ends in bounds (H10, between_plays), with or without a T pressed while it was live."""
    extras = dict(plays=1, handled=0, last_offense=1, last_kind="run", running=True, pending=0, left=left,
                  period=period or quarter, postseason=postseason)
    extras.update(more)
    rig = scene(tmp_path, quarter=quarter, extras=extras)
    rig.rnd.source = ScriptedRandom([], seed=seed, strict=False)
    engine, rules = rig.engine, rig.rules
    engine.go_live()
    if press:
        rig.keys.post(T_KEY)
        rig.keys.pump()
        assert rules.timeout_kept and texts(rig) == [] and used(rig) == [0, 0]       # nothing is said or charged while the ball is live
    rules.after_play = True
    rules.between_plays(engine.s)
    return rig


@pytest.mark.parametrize("quarter,left,period,postseason", MOMENTS)
def test_the_time_out_is_called_when_the_play_ends_in_every_quarter_and_in_overtime(tmp_path, quarter, left, period, postseason):
    rig = end_of_play(tmp_path, quarter, left, period, postseason)
    said = texts(rig)
    assert said.count(OUT) == 1 and not any(t in said for t in NEVER)
    assert used(rig) == [1, 0] and rig.engine.s.extras.timeouts == [2, 3] and not rig.rules.timeout_kept


@pytest.mark.parametrize("quarter,left,period,postseason", MOMENTS)
def test_no_second_runs_off_after_the_play(tmp_path, quarter, left, period, postseason):
    """The tester's point: with the key the clock is stopped where the play ended; without it the seconds before the next snap run."""
    x = end_of_play(tmp_path / "t", quarter, left, period, postseason).engine.s.extras
    assert x.left == left and x.pending == 0 and not x.running
    plain = end_of_play(tmp_path / "none", quarter, left, period, postseason, press=False).engine.s.extras
    assert plain.running or plain.pending > 0 or plain.left < left


def test_the_next_menu_starts_with_the_time_out_and_says_nothing_about_a_late_key(tmp_path):
    rig = scene(tmp_path, answers=[ENTER])
    rig.rnd.source = ScriptedRandom([], seed=3, strict=False)
    engine = rig.engine
    engine.go_live()
    rig.keys.post(T_KEY)
    rig.keys.pump()
    engine.dead_ball()                                               # the play is over: the kept request is granted here
    engine.offense_menu()
    said = texts(rig)
    assert said[0] == OUT and said[1] == " you have 2 time outs left. " and said.count(OUT) == 1 and not any(t in said for t in NEVER)


@pytest.mark.parametrize("quarter,left", [(1, 700), (3, 400), (4, 90), (5, 300)])
def test_the_run_out_question_says_the_time_out_comes_when_the_play_ends(tmp_path, quarter, left):
    rig = scene(tmp_path, answers=["t", ENTER], returner=1, quarter=quarter, extras=dict(left=left, period=quarter))
    rig.engine.t_live = True
    rig.rnd.source = ScriptedRandom([], seed=5, strict=False)
    assert rig.engine.run_it_out() == rig.engine.kick_return
    said = texts(rig)
    assert said.count(X.text("NXT-18")) == 1 and OUT not in said and not any(t in said for t in NEVER) and rig.rules.timeout_kept
    assert rig.rules.grant_kept_timeout(rig.engine.s) == TIMEOUT_GRANTED and used(rig) == [1, 0]


def test_with_no_time_out_left_the_key_is_refused_in_one_sentence_and_the_clock_runs_as_without_it(tmp_path):
    rig = end_of_play(tmp_path / "t", 3, 400, timeouts=[0, 3])
    said = texts(rig)
    assert said.count(X.text("NXT-04")) == 1 and OUT not in said and used(rig) == [0, 0]
    x = rig.engine.s.extras
    plain = end_of_play(tmp_path / "none", 3, 400, press=False, timeouts=[0, 3]).engine.s.extras
    assert (x.left, x.pending, x.running) == (plain.left, plain.pending, plain.running)


def test_a_t_in_a_pause_between_periods_is_still_kept_and_granted(tmp_path):
    rig = scene(tmp_path)
    rules, s = rig.rules, rig.engine.s
    assert rules.timeout_key(s, True, None, None, "a pause between periods") == TIMEOUT_KEPT and rules.timeout_kept
    assert rules.grant_kept_timeout(s) == TIMEOUT_GRANTED and used(rig) == [1, 0]


def test_the_log_line_says_kept_and_then_granted(tmp_path):
    path = debuglog.start("detailed", str(tmp_path / "logs"))
    rig = scene(tmp_path / "rig", quarter=3)
    rules, s = rig.rules, rig.engine.s
    assert rules.timeout_key(s, True) == TIMEOUT_KEPT
    assert rules.grant_kept_timeout(s) == TIMEOUT_GRANTED
    debuglog.flush(30)
    lines = [line for line in Path(path).read_text(encoding="utf-8", errors="replace").splitlines() if "timeout_key" in line]
    assert len(lines) == 2, lines
    assert "live play" in lines[0] and "kept" in lines[0] and "called when the play ends" in lines[0] and "late" not in lines[0]
    assert "after the play" in lines[1] and "granted" in lines[1]


def test_the_late_rule_is_gone_from_the_code():
    from nfl4.extras.nfl_rules import NflRules
    from nfl4.game import rules
    assert not hasattr(rules, "TIMEOUT_LATE") and not hasattr(NflRules, "late_in_half") and not hasattr(NflRules, "late_timeout_told")


def test_the_sentence_and_the_key_help():
    from nfl4.game import key_list
    assert X.text("NXT-18").strip() == "the ball is live. you will have the time out when the play ends."
    row = [r for r in key_list.ROWS if r.id == "timeout"][0]
    assert "is called as soon as that play ends" in row.what and "so no seconds run off before the next snap" in row.what
    assert "is not kept" not in row.what and "last two minutes" not in row.what
