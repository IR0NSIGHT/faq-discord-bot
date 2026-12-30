"""Discord-independent keyword quota rules (see moderator.json in the README).

Pure stdlib only, like faq_core.py, so it can be used without a bot token or network.
"""
import json
import os
import re
from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class Rule:
    """The user may post `keyword` at most `amount_per_month` times in all `channels` together."""
    username: str
    user_id: Optional[int]  # None: the user is identified by username instead
    channels: dict          # {channel ID: name}, the names are only for human readers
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
    channels = {_parse_id(channel, "id"): str(channel["name"]).strip().lstrip("#")
                for channel in entry["channels"]}
    keyword = str(entry["keyword"]).strip().lower()
    amount = entry["amount_per_month"]
    if not (username and keyword):  # an empty keyword would match every message
        raise ValueError("username and keyword must not be empty")
    if not channels or not all(channels.values()):
        raise ValueError("channels needs at least one channel, each with a name and an id")
    if type(amount) is not int or amount < 0:
        raise ValueError("amount_per_month must be a whole number >= 0")
    return Rule(username, user_id, channels, keyword, amount)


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
            rule = _parse_rule(entry)
            if _usage_key(rule) in map(_usage_key, rules):
                raise ValueError(f"{rule.username} already has a rule for '{rule.keyword}', add the channels there")
            rules.append(rule)
        except KeyError as e:
            raise ValueError(f"{file_path}: rule {number}: missing {e}") from e
        except (TypeError, ValueError) as e:
            raise ValueError(f"{file_path}: rule {number}: {e}") from e
    return rules


def _usage_key(rule) -> str:
    return f"{rule.user_id or rule.username}|{rule.keyword}"


def parse_message_reference(text) -> Optional[tuple]:
    """(channel ID or None, message ID) from a message ID, "channelID-messageID"
    (what Discord copies with shift) or a message link. None if it is neither."""
    match = re.fullmatch(r"(?:.*?(\d+)[/-])?(\d+)", text.strip())
    if not match:
        return None
    channel_id, message_id = match.groups()
    return channel_id and int(channel_id), int(message_id)


class Quota:
    """Allowed messages per month and rule, persisted so restarts don't reset them."""

    def __init__(self, file_path):
        self._file_path = file_path
        self._used = {}  # {"2026-01": {"user|keyword": [message ID, ...]}}
        if os.path.exists(file_path):
            with open(file_path, 'r', encoding='utf-8') as file:
                self._used = json.load(file)

    def _message_ids(self, rule, month) -> list:
        return self._used.get(month, {}).get(_usage_key(rule), [])

    def count(self, rule, month) -> int:
        return len(self._message_ids(rule, month))

    def is_counted(self, rule, month, message_id) -> bool:
        return message_id in self._message_ids(rule, month)

    def use(self, rules, month, message_id):
        """Count one message against all `rules`. If one of them has no quota left,
        nothing is counted and that rule is returned, otherwise None."""
        for rule in rules:
            if self.count(rule, month) >= rule.amount_per_month:
                return rule
        used = self._used.setdefault(month, {})
        for rule in rules:
            used.setdefault(_usage_key(rule), []).append(message_id)
        self._save()
        return None

    def _save(self):
        # replace atomically: the bot can exit at any time (os._exit in main.py)
        temp_path = self._file_path + ".tmp"
        with open(temp_path, 'w', encoding='utf-8') as file:
            json.dump(self._used, file, indent=4)
        os.replace(temp_path, self._file_path)


def usage_tables(rules, server_names, quota, month) -> list:
    """All rules and how much of each quota is used in `month`, as one or more
    tables that each fit into a Discord message (2000 chars).
    `server_names`: {user ID: name shown in the server}, "-" is shown for missing ones."""
    rows = [("server name", "username", "channels", "keyword", "limit", "this month")]
    rows += [(server_names.get(rule.user_id, "-").replace("`", "'"),  # ` could end the code block
              rule.username, ", ".join(rule.channels.values()), rule.keyword,
              str(rule.amount_per_month), str(quota.count(rule, month))) for rule in rules]
    widths = [max(len(cell) for cell in column) for column in zip(*rows)]
    header, *lines = ["  ".join(cell.ljust(width) for cell, width in zip(row, widths)).rstrip() for row in rows]
    tables = []
    table = header
    for line in lines:
        if len(table) + len(line) > 1900:
            tables.append(table)
            table = header
        table += "\n" + line
    tables.append(table)
    return [f"```\n{table}\n```" for table in tables]
