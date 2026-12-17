"""Turn-taking benchmark over the live call socket (/ws): barge-in reaction, false barge-in and endpointing.

Usage: python evals/bench_live_turns.py ws://127.0.0.1:8000/ws [reps]   (server started with LIVE_SESSION_SECS=3600)
BENCH_PARTS=barge,noise,endpoint selects parts. The LIVE_VAD_* values in the output are the ones this client was
given (label: client-supplied); start the server with the same values.
Synthetic speech only (edge-tts). Prints aggregate numbers only: no transcripts, no replies.

Times are on this client's clock. Sends are paced on a schedule, but every time used for scoring is measured: the
onset of a stimulus is when the packet holding its first voiced sample (or first noise sample) was actually sent,
and an event's time is when this client received it.

A trial is scored only if, at the measured onset (see valid_at_onset):
  - this trial's reply has begun (a "turn" event after the question was sent, and no later "turn"),
  - no "clear" or "interrupted" arrived between that reply's start and the onset (the reply was not already cut),
  - voiced bot audio from that reply arrived within RECENT_VOICE_SECS before the onset.
Otherwise the trial is counted as invalid. The first barge-in trial is a warm-up and is never scored.

A. Barge-in: ask a question, wait until the bot's voice is 0.5 s in, then talk over it.
   - reaction_ms: onset -> first "clear" or "interrupted" received, before the next reply's "turn" event.
   - voice_stop_ms: onset -> last voiced bot audio packet received before the next "turn" event
     (packet receipt, not speaker silence; can be slightly negative if playback was already ending).
C. False barge-in: 1.5 s of steady white noise (RMS 300 and 1000, fresh seeded noise each trial) while the bot talks;
   counts trials with a "clear" or "interrupted" after the onset and before the next "turn".
B. Endpointing: read a 12-digit reference in three groups with a pause between groups.
   - premature: a reply event arrives before the caller finished the last group, or the bot was
     interrupted by the caller's own next group (it treated the pause as the end of the turn).
   - A single reply event does not show the digits were transcribed correctly.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import time

import numpy as np

CHUNK = 640  # 20 ms of 16 kHz int16
VOICED_RMS = 500.0
VOICE = "fil-PH-BlessicaNeural"
PAUSES = [0.3, 0.5, 0.7, 1.0]
RECENT_VOICE_SECS = 0.15
NOISE_LEVELS = (300, 1000)
STOPS = ("clear", "interrupted")

Events = list[tuple[float, str]]


# ---- Scoring (pure; unit-tested in tests/test_bench_live_turns.py) ----

def reply_start(events: Events, asked: float, onset: float) -> float | None:
    """Time of this trial's reply: the only "turn" event between the question and the onset, else None."""
    turns = [t for t, k in events if k == "turn" and asked <= t < onset]
    return turns[0] if len(turns) == 1 else None


def valid_at_onset(events: Events, voiced: list[float], asked: float, onset: float,
                   recent: float = RECENT_VOICE_SECS) -> bool:
    """The reply to this trial's question was still playing, uncut, at the measured onset."""
    start = reply_start(events, asked, onset)
    if start is None:
        return False
    if any(k in STOPS and start <= t < onset for t, k in events):
        return False
    return any(start <= v <= onset and onset - v <= recent for v in voiced)


def next_turn(events: Events, after: float) -> float:
    return min([t for t, k in events if k == "turn" and t > after] + [float("inf")])


def barge_score(events: Events, voiced: list[float], onset: float) -> tuple[float, float] | None:
    """(reaction_ms, voice_stop_ms) for a valid trial, or None if the bot was not interrupted."""
    end = next_turn(events, onset)
    stops = [t for t, k in events if k in STOPS and onset <= t < end]
    if not stops:
        return None
    voice = [v for v in voiced if v < end]
    return (min(stops) - onset) * 1000, (voice[-1] - onset) * 1000


def noise_interrupted(events: Events, onset: float) -> bool:
    end = next_turn(events, onset)
    return any(k in STOPS and onset <= t < end for t, k in events)


def pct(xs, q):
    return round(float(np.percentile(np.array(xs, dtype=float), q)), 1) if xs else None


# ---- Live client ----

class Call:
    def __init__(self, ws, clock=time.perf_counter, sleep=asyncio.sleep):
        self.ws = ws
        self.now, self.sleep = clock, sleep
        self.events: Events = []  # (receipt time, kind) for turn / clear / interrupted
        self.voiced: list[float] = []  # receipt times of voiced bot audio packets
        self.core_ms: list[float] = []
        self.schedule = 0.0  # send pacing, shared by consecutive talk() calls

    async def reader(self):
        async for m in self.ws:
            now = self.now()
            if isinstance(m, bytes):
                a = np.frombuffer(m[: len(m) // 2 * 2], dtype="<i2").astype(np.float32)
                if a.size and np.sqrt(np.mean(a * a)) > VOICED_RMS:
                    self.voiced.append(now)
            else:
                e = json.loads(m)
                kind = e.get("type")
                if kind == "state":
                    kind = e.get("state")
                if kind in ("turn", *STOPS):
                    self.events.append((now, kind))
                if kind == "turn":
                    self.core_ms.append((e.get("timings") or {}).get("core_ms") or 0)

    def reset(self):
        self.events, self.voiced = [], []

    async def talk(self, data: bytes, mark: int = 0) -> float:
        """Send audio in real time (a plain sleep(0.02) lasts ~31 ms on Windows, so pacing follows a schedule).

        Returns the measured send time of the packet holding byte offset `mark` (the first voiced sample)."""
        if self.now() - self.schedule > 0.1:  # idle since the last send: restart the schedule
            self.schedule = self.now()
        sent_mark = None
        for j in range(0, len(data), CHUNK):
            t = self.now()
            await self.ws.send(data[j:j + CHUNK])
            if sent_mark is None and j + CHUNK > mark:
                sent_mark = t
            self.schedule += 0.02
            await self.sleep(max(0.0, self.schedule - self.now()))
        return sent_mark if sent_mark is not None else self.now()

    async def silence(self, secs: float):
        await self.talk(bytes(CHUNK * int(secs / 0.02)))

    async def settle(self, max_wait=40.0):
        """Send silence until the bot has had no voice and no event for 8 s."""
        start = self.now()
        while self.now() - start < max_wait:
            await self.silence(0.2)
            last = max([start] + self.voiced[-1:] + [t for t, _ in self.events])
            if self.now() - last > 8.0:
                return

    async def wait_for_reply(self, asked: float):
        """Wait (max 15 s) for this trial's reply, then until its voice is 0.5 s in. Validity is judged later."""
        t0 = self.now()
        while self.now() - t0 < 15:
            turns = [t for t, k in self.events if k == "turn" and t >= asked]
            first = [v for v in self.voiced if turns and v >= turns[0]]
            if first:
                while self.now() - first[0] < 0.5:
                    await self.silence(0.02)
                return
            await self.silence(0.1)


async def pcm_for(text: str) -> tuple[bytes, int]:
    """Synthetic speech trimmed to its voiced span, and the byte offset of the first voiced sample."""
    from voicebot.speech.audio import decode
    from voicebot.speech.tts import _edge

    pcm = decode(await _edge(text, VOICE), 16000)
    v = np.where(np.abs(pcm) > 0.02)[0]
    start = max(v[0] - 800, 0)  # keep up to 50 ms either side
    pcm = pcm[start: v[-1] + 800]
    return (np.clip(pcm, -1, 1) * 32767).astype("<i2").tobytes(), int(v[0] - start) * 2


async def main(url: str, reps: int, parts: list[str]) -> None:
    import websockets

    ask, _ = await pcm_for("Magandang umaga po, pa-check naman po ng balance ko sa wallet.")
    over, over_mark = await pcm_for("Teka lang po, sandali.")
    lead, _ = await pcm_for("Pa-check po ng transfer, ang reference number ko ay")
    groups = [(await pcm_for(g))[0] for g in ("walo walo isa dalawa", "tatlo apat lima anim", "pito walo siyam zero")]
    barge = {"reaction": [], "voice_stop": [], "missed": 0, "invalid": 0}
    rng = np.random.default_rng(7)
    false_barge = {lvl: {"n": 0, "interrupted": 0, "invalid": 0} for lvl in NOISE_LEVELS}
    endp = {p: {"n": 0, "premature": 0, "no_reply": 0, "clean": 0} for p in PAUSES}

    async with websockets.connect(url, max_size=None) as ws:
        c = Call(ws)
        task = asyncio.create_task(c.reader())
        await c.silence(1.0)
        await c.settle()  # greeting
        # A. Barge-in
        for i in range(reps + 1 if "barge" in parts else 0):
            c.reset()
            asked = await c.talk(ask)
            await c.silence(0.8)
            await c.wait_for_reply(asked)
            onset = await c.talk(over, over_mark)
            await c.silence(0.8)
            await c.settle()
            if i == 0:  # warm-up
                continue
            if not valid_at_onset(c.events, c.voiced, asked, onset):
                barge["invalid"] += 1
                continue
            score = barge_score(c.events, c.voiced, onset)
            if score is None:
                barge["missed"] += 1
            else:
                barge["reaction"].append(score[0])
                barge["voice_stop"].append(score[1])
        # C. False barge-in: steady background noise (no speech) while the bot talks must not stop it.
        for lvl in NOISE_LEVELS:
            for _ in range(reps if "noise" in parts else 0):
                c.reset()
                asked = await c.talk(ask)
                await c.silence(0.8)
                await c.wait_for_reply(asked)
                noise = (rng.standard_normal(16000 * 3 // 2) * lvl).clip(-32767, 32767).astype("<i2").tobytes()
                onset = await c.talk(noise)
                await c.silence(0.5)
                await c.settle()
                if not valid_at_onset(c.events, c.voiced, asked, onset):
                    false_barge[lvl]["invalid"] += 1
                    continue
                false_barge[lvl]["n"] += 1
                false_barge[lvl]["interrupted"] += int(noise_interrupted(c.events, onset))
        # B. Endpointing
        for p in (PAUSES if "endpoint" in parts else []):
            for _ in range(reps):
                c.reset()
                begin = time.perf_counter()
                await c.talk(lead)
                await c.silence(0.3)
                for i, g in enumerate(groups):
                    await c.talk(g)
                    if i < len(groups) - 1:
                        await c.silence(p)
                done = time.perf_counter()
                await c.settle()
                # Premature: a reply before the reading ended, or the caller's own digits interrupting a reply.
                early = [k for t, k in c.events if begin + 0.3 <= t < done]  # ignore a stale event at the start
                late = [t for t, k in c.events if t >= done and k == "turn"]
                endp[p]["n"] += 1
                endp[p]["premature"] += int(bool(early))
                endp[p]["no_reply"] += int(not early and not late)
                endp[p]["clean"] += int(not early and len(late) == 1)
                if late:
                    endp[p].setdefault("reply_after_end_ms", []).append(round((min(late) - done) * 1000))
        task.cancel()

    print(json.dumps({
        "url_kind": "tunnel" if url.startswith("wss") else "local", "reps": reps, "vad_stop_secs": 0.6,
        "barge_in_ms": {"n": len(barge["reaction"]), "missed": barge["missed"], "invalid": barge["invalid"],
                        "reaction_p50": pct(barge["reaction"], 50), "reaction_p95": pct(barge["reaction"], 95),
                        "voice_stop_p50": pct(barge["voice_stop"], 50), "voice_stop_p95": pct(barge["voice_stop"], 95)},
        "false_barge_in": {f"noise_rms_{k}": v for k, v in false_barge.items()},
        "vad_client_supplied": {k: os.environ.get(k) for k in
                                ("LIVE_VAD_START_SECS", "LIVE_VAD_CONFIDENCE", "LIVE_VAD_MIN_VOLUME")},
        "core_ms_p50": pct(c.core_ms, 50), "core_ms_max": max(c.core_ms) if c.core_ms else None,
        "endpointing": {f"pause_{p}s": {**v, "clean_rate": round(v["clean"] / max(v["n"], 1), 2)}
                        for p, v in endp.items()},
    }, indent=1))


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 10,
                     os.environ.get("BENCH_PARTS", "barge,endpoint,noise").split(",")))
