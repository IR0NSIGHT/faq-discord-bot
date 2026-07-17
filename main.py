# This example requires the 'message_content' intent.
import asyncio
import difflib
import json
import os
import re
import subprocess
import sys
import threading
import time

import interactions


def load_faq_json(file_path):
    if not os.path.exists(file_path):
        # File doesn't exist, create it
        with open(file_path, 'w') as file:
            file.write('{}')  # Writing an empty JSON object if you want an empty file
        print(f"Created faq {file_path}")
    with open(file_path, 'r') as file:
        data = json.load(file)
    return data


def read_file_as_string(file_path):
    with open(file_path, 'r') as file:
        file_contents = file.read()
    return file_contents


key_file_path = "./key"
faq_dict_path = "./faq.json"
git_token_path = "./git_token"
repo_slug = "IR0NSIGHT/faq-discord-bot"      # for the authenticated push URL
push_interval_seconds = 86400                 # once a day
log_channel_id = None                          # channel ID (int) for startup/shutdown messages; None disables them
faq_list = load_faq_json(faq_dict_path)
reserved = ["list"]
git_lock = threading.Lock()                   # serialize faq.json writes vs. git add


def format_faq_list() -> str:
    keys = sorted(set(sorted_keys()))  # set() dedupes 'help'/'list' if also real entries
    groups = {}
    for k in keys:
        first = k[0].upper() if k[0].isalpha() else "#"
        groups.setdefault(first, []).append(k)
    lines = [f"# {len(keys)} available faqs"]
    for letter in sorted(groups):
        lines.append(f"**{letter}**  " + " ".join(f"`{k}`" for k in groups[letter]))
    return "\n".join(lines)


def search_faq(query, limit=5):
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


def _format_entry(key) -> str:
    faq = faq_list[key]
    return "## " + faq["question"] + "\nkey: " + key + "\n" + faq["answer"]


def handle_faq(key) -> str:
    if key == "list":
        return format_faq_list()
    if key in faq_list:
        return _format_entry(key)
    # no exact match -> fuzzy full-text fallback
    results = search_faq(key)
    if not results:
        return f"No FAQ found for '{key}'. Try `/faq list`."
    best_key, best_score = results[0]
    gap = best_score - (results[1][1] if len(results) > 1 else 0.0)
    if best_score >= 0.75 and (len(results) == 1 or gap >= 0.15):
        return f"_closest match for '{key}': `{best_key}`_\n" + _format_entry(best_key)
    suggestions = " ".join(f"`{k}`" for k, _ in results)
    return f"No exact match for '{key}'. Did you mean: {suggestions}\n(use `/faq <key>`)"


def save_faq():
    with git_lock:
        with open(faq_dict_path, 'w') as file:
            json.dump(faq_list, file, indent=4)  # indent=4 for pretty formatting


def commit_and_push_faq(editor=None):
    """Commit faq.json and push it to origin/master, but only if it changed.

    If ``editor`` (a Discord username) is given, it becomes the git *author* so
    the history records who edited the FAQ; the committer stays 'faq-bot'.
    Safe to call from any thread. Never prints the token or the push URL.
    """
    with git_lock:
        subprocess.run(["git", "add", "faq.json"], check=True)
        # returncode 0 means nothing is staged -> no change since last push
        if subprocess.run(
            ["git", "diff", "--cached", "--quiet", "--", "faq.json"]
        ).returncode == 0:
            return
        commit_cmd = [
            "git",
            "-c", "user.name=faq-bot",
            "-c", "user.email=faq-bot@users.noreply.github.com",
            "commit",
        ]
        if editor:
            # author = the Discord user who made the edit (audit trail).
            # A '<email>' is required or git treats --author as a search pattern.
            commit_cmd += ["--author", f"{editor} <{editor}@discord>"]
            message = f"faq.json edit by {editor}"
        else:
            message = "auto-update faq.json"
        commit_cmd += ["-m", message]
        subprocess.run(commit_cmd, check=True)
    token = read_file_as_string(git_token_path).strip()
    push_url = f"https://x-access-token:{token}@github.com/{repo_slug}.git"
    # push the (possibly detached) HEAD onto master; capture output so the
    # token-bearing URL never lands in the logs on failure
    result = subprocess.run(
        ["git", "push", push_url, "HEAD:master"],
        capture_output=True, text=True,
    )
    if result.returncode == 0:
        print("pushed faq.json to origin/master")
    else:
        print("faq.json push failed (will retry next cycle)")


def editor_name(ctx):
    """Best-effort Discord username of whoever invoked the command, for the
    commit author. Falls back across attribute shapes; 'unknown' if unavailable."""
    author = getattr(ctx, "author", None)
    user = getattr(author, "user", None) or getattr(ctx, "user", None)
    username = getattr(user, "username", None) or getattr(author, "name", None)
    return str(username).strip() if username else "unknown"


def push_faq_async(editor=None):
    """Fire-and-forget commit+push after an edit, off the event loop thread so
    the git/network call never blocks the bot. git_lock serializes overlaps."""
    threading.Thread(target=commit_and_push_faq, args=(editor,), daemon=True).start()


def restart_if_remote_updated():
    """If origin/master moved ahead of us, exit so ferox_startup.sh restarts the
    bot and 'git reset --hard origin/master' picks up the new faq.json.

    Must run AFTER commit_and_push_faq() so local edits are already on the remote
    and can't be lost by the restart's reset --hard. If local and remote have
    DIVERGED (both sides changed, e.g. our push was rejected), we do NOT restart,
    because that would discard the local faq.json changes.
    """
    subprocess.run(["git", "fetch", "origin", "master"], check=True)  # public repo: no token needed
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True
    ).stdout.strip()
    remote = subprocess.run(
        ["git", "rev-parse", "origin/master"], capture_output=True, text=True, check=True
    ).stdout.strip()
    if head == remote:
        return  # already in sync
    # remote differs; only restart when we can fast-forward to it (HEAD is an
    # ancestor of origin/master) -> a pure remote update with no local divergence
    if subprocess.run(
        ["git", "merge-base", "--is-ancestor", "HEAD", "origin/master"]
    ).returncode == 0:
        print("origin/master updated; exiting so the restart picks up the new faq.json")
        announce_blocking("🔄 FAQ bot restarting to pick up a remote faq.json update")
        os._exit(0)  # sys.exit() from a non-main thread only kills the thread, not the process
    else:
        print("WARNING: local and origin/master diverged; not restarting (would lose local faq.json changes)")


def _push_loop():
    while True:
        time.sleep(push_interval_seconds)
        try:
            commit_and_push_faq()          # 1. never lose local changes
            restart_if_remote_updated()    # 2. pick up remote edits via restart
        except Exception as e:
            print(f"push loop error: {e}")


def sorted_keys():
    return sorted(list(faq_list.keys()) + ["list", "help"])


def set_faq(key, value):
    if key in reserved:
        return False
    faq_list[key] = value
    save_faq()
    return True


def get_def_faq(key):
    if key in faq_list:
        return faq_list[key]
    else:
        return {"question": "?", "answer": "!"}


def del_faq(key):
    if key in reserved:
        return False
    if key not in faq_list:
        return True
    del faq_list[key]
    save_faq()
    return True


token = read_file_as_string(key_file_path)
bot = interactions.Client(token=token,
                          default_scope=474510862514782208)

_bot_loop = None  # captured on_start so background threads can post to Discord


async def announce(message):
    """Post a message to the log channel (no-op if log_channel_id is unset)."""
    if not log_channel_id:
        return
    try:
        channel = await interactions.get(bot, interactions.Channel, object_id=log_channel_id)
        await channel.send(message)
    except Exception as e:
        print(f"announce failed: {e}")


def announce_blocking(message):
    """Post to the log channel from a non-event-loop thread and wait for it,
    so a message goes out before the caller exits the process."""
    if not log_channel_id or _bot_loop is None:
        return
    try:
        asyncio.run_coroutine_threadsafe(announce(message), _bot_loop).result(timeout=10)
    except Exception as e:
        print(f"announce_blocking failed: {e}")


@bot.event
async def on_start():
    # on_start fires exactly once (unlike on_ready, which repeats on reconnect)
    global _bot_loop
    _bot_loop = asyncio.get_running_loop()
    await announce("✅ FAQ bot started")


@bot.command(
    name="faq",
    description="Get answers to frequently asked questions.",
    options=[
        interactions.Option(
            name="key",
            description="Key of the faq",
            type=interactions.OptionType.STRING,
            required=True
        ),
    ],
)
async def faq_key(ctx: interactions.CommandContext, key: str):
    """This is the first command I made!"""
    await ctx.send(handle_faq(key))


@bot.command(
    name="faq_set",
    description="Set answers to frequently asked questions.",
    default_member_permissions=interactions.Permissions.MANAGE_MESSAGES,
    options=[
        interactions.Option(
            name="key",
            description="Key of the faq",
            type=interactions.OptionType.STRING,
            required=True,
        ),
        interactions.Option(
            name="type",
            description="type of the entry",
            type=interactions.OptionType.STRING,
            required=True,
            choices=[interactions.Choice(name="Question", value="question"),
                     interactions.Choice(name="Answer", value="answer")],
        ),
        interactions.Option(
            name="text",
            description="Text for chosen type",
            type=interactions.OptionType.STRING,
            required=True,
        ),
    ],
)
async def faq_set(ctx: interactions.CommandContext, key: str, type: str, text: str):
    """This is the first command I made!"""
    entry = get_def_faq(key)
    entry[type] = text.replace("\\n", "\n").replace("\\t", "\t")
    success = set_faq(key, entry)
    if success:
        push_faq_async(editor_name(ctx))
    await ctx.send(f"{key} -> {text} ({type})\n{'success' if success else 'failed'}")


@bot.command(
    name="faq_show",
    description="Show raw entry for editing.",
    options=[
        interactions.Option(
            name="key",
            description="Key of the faq",
            type=interactions.OptionType.STRING,
            required=True,
        ),
    ],
    default_member_permissions=interactions.Permissions.MANAGE_MESSAGES,
)
async def faq_show(ctx: interactions.CommandContext, key: str):
    if key in faq_list:
        faq_a = faq_list[key]["answer"].replace("\n", "\\n").replace("\t", "\\t")
        faq_q = faq_list[key]["question"].replace("\n", "\\n").replace("\t", "\\t")
        await ctx.send(f"raw entry for _{key}_:\n```\n{faq_q}```\n```\n{faq_a}```")
    else:
        await ctx.send(f"unknown entry {key}")



@bot.command(
    name="faq_del",
    description="Delete faq entry.",
    options=[
        interactions.Option(
            name="key",
            description="Key of the faq",
            type=interactions.OptionType.STRING,
            required=True,
        ),
    ],
    default_member_permissions=interactions.Permissions.MANAGE_MESSAGES,
)
async def faq_del(ctx: interactions.CommandContext, key: str):
    success = del_faq(key)
    if success:
        push_faq_async(editor_name(ctx))
    await ctx.send(f"delete {key}: {'success' if success else 'failed'}")



@bot.command(
    name="faq_key",
    description="Change key of faq entry.",
    options=[
        interactions.Option(
            name="old_key",
            description="Key of the faq",
            type=interactions.OptionType.STRING,
            required=True,
        ),
        interactions.Option(
            name="new_key",
            description="Key of the faq",
            type=interactions.OptionType.STRING,
            required=True,
        ),
    ],
    default_member_permissions=interactions.Permissions.MANAGE_MESSAGES,
)
async def faq_change_key(ctx: interactions.CommandContext, old_key: str, new_key: str):
    if old_key in faq_list:
        faq = faq_list[old_key]
        faq_list[new_key] = faq
        del_faq(old_key)
        push_faq_async(editor_name(ctx))
        await ctx.send(f"change {old_key} to {new_key}")
    else:
        await ctx.send(f"invalid key: {old_key}")




@bot.command(
    name="faq_stop",
    description="Exit the bot (for autorestart).",
    default_member_permissions=interactions.Permissions.MANAGE_MESSAGES,
)
async def exit_bot(ctx):
    await ctx.send("Exiting bot...")
    await announce("🛑 FAQ bot shutting down (/faq_stop)")
    try:
        commit_and_push_faq()  # persist edits before the autorestart wipes them
    except Exception as e:
        print(f"push on exit failed: {e}")
    sys.exit()

print(f"start bot with token {token}")
threading.Thread(target=_push_loop, daemon=True).start()
bot.start()
