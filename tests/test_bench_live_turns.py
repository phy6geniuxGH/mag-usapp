"""Scoring rules of evals/bench_live_turns.py on fixed event sequences and a fake clock (no server, no GPU)."""

import asyncio

from evals.bench_live_turns import (
    CHUNK,
    Call,
    barge_score,
    noise_interrupted,
    reply_start,
    valid_at_onset,
)

ASKED, TURN, ONSET = 0.0, 2.0, 3.0
VOICE = [2.1 + 0.02 * k for k in range(45)]  # reply audio 2.10 .. 2.98 s


def test_valid_trial():
    assert valid_at_onset([(TURN, "turn")], VOICE, ASKED, ONSET)


def test_no_reply_yet_is_invalid():
    assert not valid_at_onset([], VOICE, ASKED, ONSET)


def test_reply_already_cut_before_onset_is_invalid():
    # A "clear" 40 ms before the stimulus: the reply was no longer playing.
    assert not valid_at_onset([(TURN, "turn"), (ONSET - 0.04, "clear")], VOICE, ASKED, ONSET)


def test_superseding_reply_before_onset_is_invalid():
    assert reply_start([(TURN, "turn"), (2.9, "turn")], ASKED, ONSET) is None
    assert not valid_at_onset([(TURN, "turn"), (2.9, "turn")], VOICE, ASKED, ONSET)


def test_stale_voice_is_invalid():
    # Last voiced packet 190 ms before the measured onset (reply finished early).
    voice = [v for v in VOICE if v <= ONSET - 0.19]
    assert not valid_at_onset([(TURN, "turn")], voice, ASKED, ONSET)
    assert valid_at_onset([(TURN, "turn")], voice, ASKED, ONSET - 0.05)


def test_voice_from_before_the_reply_does_not_count():
    assert not valid_at_onset([(TURN, "turn")], [1.95], ASKED, 2.05)


def test_barge_score_is_bounded_by_the_next_reply():
    events = [(TURN, "turn"), (3.2, "clear"), (5.0, "turn"), (6.0, "clear")]
    voice = VOICE + [3.18, 5.1, 5.2]  # 5.1 and 5.2 belong to the next reply
    reaction, stop = barge_score(events, voice, ONSET)
    assert round(reaction) == 200 and round(stop) == 180


def test_barge_missed_when_only_the_next_reply_is_cleared():
    assert barge_score([(TURN, "turn"), (5.0, "turn"), (5.5, "clear")], VOICE, ONSET) is None


def test_noise_ignores_pre_onset_and_next_reply_stops():
    assert not noise_interrupted([(TURN, "turn"), (ONSET - 0.04, "clear"), (5.0, "turn"), (5.2, "clear")], ONSET)
    assert noise_interrupted([(TURN, "turn"), (3.3, "interrupted")], ONSET)


class _Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


class _LaggyWS:
    """Each send takes 5 ms; the first one stalls 80 ms (a scheduling lag)."""

    def __init__(self, clock):
        self.clock, self.sends = clock, 0

    async def send(self, _data):
        self.clock.t += 0.08 if self.sends == 0 else 0.005
        self.sends += 1


def test_onset_is_the_measured_send_time_not_the_schedule():
    clock = _Clock()

    async def sleep(secs):
        clock.t += secs

    c = Call(_LaggyWS(clock), clock=clock, sleep=sleep)
    c.schedule = clock.t  # schedule says the clip starts now
    start = clock.t
    onset = asyncio.run(c.talk(bytes(CHUNK * 5), mark=CHUNK * 2 + 10))  # first voiced sample in the third packet
    # The schedule would put the third packet at +40 ms; the lag means it was sent later, and that is what counts.
    assert onset - start > 0.08
    # A "clear" received between the scheduled and the measured onset is before the stimulus, so it cannot count.
    assert not noise_interrupted([(start - 1, "turn"), (start + 0.06, "clear")], onset)
