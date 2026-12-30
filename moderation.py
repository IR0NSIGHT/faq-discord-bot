"""Discord-independent keyword quota rules (see moderator.json in the README).

Pure stdlib only, like faq_core.py, so it can be used without a bot token or network.
"""
import json
import os
from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class Rule:
    """The user may post `keyword` in the channel at most `amount_per_month` times."""
    username: str
    user_id: Optional[int]  # None: the user is identified by username instead
    channel_name: str       # only for human readers, channel_id decides
    channel_id: int
    keyword: str
    amount_per_month: int

    def matches_message(self, user_id, username, content) -> bool:
        if self.user_id is None:
            is_user = self.username == username.lower()
        else:
            is_user = self.user_id == int(user_id)
        return is_user and self.keyword in content.lower()


def _parse_id(entry, field) -> int:
    value = str(entry[field]).strip()
    if not value.isdecimal():
        raise ValueError(f"{field} must be a Discord ID, not '{value}'")
    return int(value)


def _parse_rule(entry) -> Rule:
    username = str(entry["username"]).strip().lstrip("@").lower()
    user_id = _parse_id(entry, "user_id") if "user_id" in entry else None
    channel_name = str(entry["channel_name"]).strip().lstrip("#")
    channel_id = _parse_id(entry, "channel_id")
    keyword = str(entry["keyword"]).strip().lower()
    amount = entry["amount_per_month"]
    if not (username and channel_name and keyword):  # an empty keyword would match every message
        raise ValueError("username, channel_name and keyword must not be empty")
    if type(amount) is not int or amount < 0:
        raise ValueError("amount_per_month must be a whole number >= 0")
    return Rule(username, user_id, channel_name, channel_id, keyword, amount)


def load_rules(file_path) -> list:
    if not os.path.exists(file_path):
        return []
    with open(file_path, 'r', encoding='utf-8') as file:
        entries = json.load(file)
    if not isinstance(entries, list):
        raise ValueError(f"{file_path}: expected a list of rules")
    rules = []
    for number, entry in enumerate(entries, start=1):
        try:
            rules.append(_parse_rule(entry))
        except KeyError as e:
            raise ValueError(f"{file_path}: rule {number}: missing {e}") from e
        except (TypeError, ValueError) as e:
            raise ValueError(f"{file_path}: rule {number}: {e}") from e
    return rules


def _usage_key(rule) -> str:
    return f"{rule.user_id or rule.username}|{rule.channel_id}|{rule.keyword}"


class Quota:
    """Allowed messages per month and rule, persisted so restarts don't reset them."""

    def __init__(self, file_path):
        self._file_path = file_path
        self._used = {}  # {"2026-01": {"user|channel_id|keyword": count}}
        if os.path.exists(file_path):
            with open(file_path, 'r', encoding='utf-8') as file:
                self._used = json.load(file)

    def count(self, rule, month) -> int:
        return self._used.get(month, {}).get(_usage_key(rule), 0)

    def use(self, rules, month):
        """Count one message against all `rules`. If one of them has no quota left,
        nothing is counted and that rule is returned, otherwise None."""
        for rule in rules:
            if self.count(rule, month) >= rule.amount_per_month:
                return rule
        used = self._used.setdefault(month, {})
        for rule in rules:
            used[_usage_key(rule)] = self.count(rule, month) + 1
        self._save()
        return None

    def _save(self):
        # replace atomically: the bot can exit at any time (os._exit in main.py)
        temp_path = self._file_path + ".tmp"
        with open(temp_path, 'w', encoding='utf-8') as file:
            json.dump(self._used, file, indent=4)
        os.replace(temp_path, self._file_path)


def format_usage(rules, quota, month) -> str:
    """Table of all rules and how much of each quota is used in `month`."""
    rows = [("user", "channel", "keyword", "limit", "this month")]
    rows += [(rule.username, rule.channel_name, rule.keyword,
              str(rule.amount_per_month), str(quota.count(rule, month))) for rule in rules]
    widths = [max(len(cell) for cell in column) for column in zip(*rows)]
    lines = ["  ".join(cell.ljust(width) for cell, width in zip(row, widths)).rstrip() for row in rows]
    return "```\n" + "\n".join(lines) + "\n```"
