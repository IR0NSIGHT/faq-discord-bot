"""Discord-independent FAQ data + search logic.

Shared by the bot (main.py) and the local CLI tester (faq_cli.py) so both run the
exact same matching behaviour. Pure stdlib only -- no 'interactions' import -- so
it can be used headless without a bot token or network.
"""
import difflib
import json
import os
import re


def load_faq_json(file_path):
    if not os.path.exists(file_path):
        # File doesn't exist, create it
        with open(file_path, 'w') as file:
            file.write('{}')  # Writing an empty JSON object if you want an empty file
        print(f"Created faq {file_path}")
    with open(file_path, 'r') as file:
        data = json.load(file)
    return data


def sorted_keys(faq_list):
    return sorted(list(faq_list.keys()) + ["list", "help"])


def format_faq_list(faq_list) -> str:
    keys = sorted(set(sorted_keys(faq_list)))  # set() dedupes 'help'/'list' if also real entries
    groups = {}
    for k in keys:
        first = k[0].upper() if k[0].isalpha() else "#"
        groups.setdefault(first, []).append(k)
    lines = [f"# {len(keys)} available faqs"]
    for letter in sorted(groups):
        lines.append(f"**{letter}**  " + " ".join(f"`{k}`" for k in groups[letter]))
    return "\n".join(lines)


def search_faq(faq_list, query, limit=5):
    """Rank faq entries against a non-exact query, scoring key/question/answer.
    Returns [(key, score), ...] best first; empty if nothing clears the floor."""
    q = query.lower().strip()
    q_words = [w for w in re.split(r"[^a-z0-9]+", q) if w]  # split on spaces, -, _, . and punctuation
    if len("".join(q_words)) < 2:  # ignore empty / punctuation-only / 1-char queries
        return []
    n = len(q_words)
    results = {}
    for key, entry in faq_list.items():
        k = key.lower()
        question = str(entry.get("question", "")).lower()
        answer = str(entry.get("answer", "")).lower()
        # whole-query substring, field-weighted (key > question > answer)
        if q == k:
            score = 1.0
        elif q in k:
            score = 0.95
        elif q in question:
            score = 0.8
        elif q in answer:
            score = 0.6
        else:
            score = 0.0
        # typo tolerance on the key name
        score = max(score, difflib.SequenceMatcher(None, q, k).ratio() * 0.9)
        # fraction of query words present per field (0 hits contributes nothing)
        if n:
            frac_k = sum(1 for w in q_words if w in k) / n
            frac_q = sum(1 for w in q_words if w in question) / n
            frac_a = sum(1 for w in q_words if w in answer) / n
            score = max(score, 0.9 * frac_k, 0.7 * frac_q, 0.5 * frac_a)
        if score >= 0.45:
            results[key] = score
    return sorted(results.items(), key=lambda kv: kv[1], reverse=True)[:limit]


def _format_entry(faq_list, key) -> str:
    faq = faq_list[key]
    return "## " + faq["question"] + "\nkey: " + key + "\n" + faq["answer"]


def handle_faq(faq_list, key) -> str:
    if key == "list":
        return format_faq_list(faq_list)
    if key in faq_list:
        out = _format_entry(faq_list, key)
        # surface sibling keys that contain the query (e.g. import -> importheightmaps, 26.1import)
        related = sorted(k for k in faq_list
                         if k != key and key.lower() in k.lower())
        if related:
            out += "\n\n_related: " + " ".join(f"`{k}`" for k in related) + "_"
        return out
    # no exact match -> fuzzy full-text fallback
    results = search_faq(faq_list, key)
    if not results:
        return f"No FAQ found for '{key}'. Try `/faq list`."
    best_key, best_score = results[0]
    gap = best_score - (results[1][1] if len(results) > 1 else 0.0)
    if best_score >= 0.75 and (len(results) == 1 or gap >= 0.15):
        return f"_closest match for '{key}': `{best_key}`_\n" + _format_entry(faq_list, best_key)
    suggestions = " ".join(f"`{k}`" for k, _ in results)
    return f"No exact match for '{key}'. Did you mean: {suggestions}\n(use `/faq <key>`)"
