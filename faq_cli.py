"""Local FAQ tester -- query the FAQ search without Discord.

Runs the exact same logic the bot uses (faq_core), so what you see here is what
/faq would return. No bot token or network needed.

Usage:
  python faq_cli.py                  # interactive prompt
  python faq_cli.py <query...>       # one-shot: print the /faq reply for a query
  python faq_cli.py -s <query...>    # one-shot: print ranked search scores

In the interactive prompt:
  <query>        show the /faq reply (exact, closest match, did-you-mean, or none)
  ?<query>       show the ranked search scores (for tuning)
  list           show the grouped key list
  Ctrl-C / Ctrl-D to quit
"""
import sys

import faq_core

FAQ_PATH = "./faq.json"


def show_scores(faq_list, query):
    results = faq_core.search_faq(faq_list, query)
    if not results:
        print("  (no matches above threshold)")
        return
    for key, score in results:
        print(f"  {score:.2f}  {key}")


def main():
    faq_list = faq_core.load_faq_json(FAQ_PATH)
    args = sys.argv[1:]

    if args:  # one-shot mode
        if args[0] in ("-s", "--scores"):
            show_scores(faq_list, " ".join(args[1:]))
        else:
            print(faq_core.handle_faq(faq_list, " ".join(args)))
        return

    # interactive mode
    print(f"Loaded {len(faq_list)} faqs from {FAQ_PATH}.")
    print("Type a query, '?<query>' for scores, 'list', or Ctrl-C to quit.\n")
    while True:
        try:
            query = input("faq> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not query:
            continue
        if query.startswith("?"):
            show_scores(faq_list, query[1:].strip())
        else:
            print(faq_core.handle_faq(faq_list, query))
        print()


if __name__ == "__main__":
    main()
