"""Text REPL for the bot: type what a caller would say, see the redacted input,
the spoken reply, the trace and the processing time.

Usage:
    python -m voicebot.cli            # uses Ollama if running
    python -m voicebot.cli --no-llm   # deterministic only
"""

from __future__ import annotations

import argparse

from voicebot.orchestrator import Session, turn


def main() -> None:
    """Run the REPL until EOF or 'exit'."""
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-llm", action="store_true")
    ap.add_argument("--trace", action="store_true")
    args = ap.parse_args()
    s = Session(use_llm=not args.no_llm)
    print("Mag-usapp, CurieMeowPay voice assistant (text mode). Type 'exit' to quit.")
    while True:
        try:
            u = input("you> ").strip()
        except EOFError:
            break
        if u.lower() in {"exit", "quit"}:
            break
        r = turn(s, u)
        print(f"bot> {r['reply']}   ({r['ms']} ms)")
        if args.trace:
            for step in r["trace"]:
                print("     ", step)


if __name__ == "__main__":
    main()
