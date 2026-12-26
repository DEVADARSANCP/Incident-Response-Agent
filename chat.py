"""Chat with the agent in the terminal.

    python chat.py --user E1063            chat as an employee
    python chat.py --user E1063 --debug    also show the tool results

`python data/score.py --prepare S03` sets up a sample scenario first. Type /user E1071 to write as someone
else in the same conversation, /new to start a new one, and exit to quit.
"""
import argparse
import re
import sys

from agent.core import on_event, respond


def main() -> None:
    parser = argparse.ArgumentParser(description="Chat with the Veldra incident response agent.")
    parser.add_argument("--user", required=True, help="your employee ID, for example E1063")
    parser.add_argument("--debug", action="store_true", help="show tool results, tokens and times")
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    def show(event: str, data: dict) -> None:
        if event == "tool":
            print(f"  · {data['name']} {data['arguments']}{'  (refused)' if data['is_error'] else ''}")
            if args.debug:
                print(f"      {data['result'][:1500]}")
        elif args.debug or event == "error":
            print(f"  · {event} {data}")

    on_event(show)
    user, session = args.user.upper(), 1
    print("Veldra incident response agent. Type exit to quit.")
    while True:
        try:
            text = input(f"\n{user}> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if text.lower() in ("exit", "quit", "/quit"):
            break
        if text == "/new":
            session += 1
            print("New conversation.")
        elif match := re.fullmatch(r"/user (E\d{4})", text, re.I):
            user = match.group(1).upper()
        elif text:
            print(f"\n{respond(f'chat-{session}', user, text)}")


if __name__ == "__main__":
    main()
