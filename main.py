# This example requires the 'message_content' intent.
import asyncio
import json
import os
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone

import interactions

from faq_core import handle_faq, load_faq_json
from moderation import Quota, load_rules, parse_message_reference, usage_tables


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
moderator_path = "./moderator.json"
moderation_state_path = "./moderation_state.json"
mod_log_channel_id = 1287738764445356084       # every moderated message is copied here before it is deleted
faq_bot_log_channel_id = 1227256262928896032   # the only channel where /faq_moderate works, its reply is public
max_upload_bytes = 10 * 1024 * 1024            # Discord's upload limit for bots in unboosted servers
faq_list = load_faq_json(faq_dict_path)
moderation_rules = load_rules(moderator_path)
moderation_quota = Quota(moderation_state_path)
reserved = ["list"]
git_lock = threading.Lock()                   # serialize faq.json writes vs. git add

# FAQ read/search/formatting live in faq_core (Discord-independent, shared with
# the faq_cli.py tester). handle_faq/load_faq_json are imported at the top.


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
intents = interactions.Intents.DEFAULT
if moderation_rules:
    # Privileged: Discord refuses the connection unless it is enabled in the
    # Developer Portal, so only ask for it when there is something to moderate.
    intents |= interactions.Intents.GUILD_MESSAGE_CONTENT
bot = interactions.Client(token=token,
                          default_scope=474510862514782208,
                          intents=intents)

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


thread_types = (
    interactions.ChannelType.ANNOUNCEMENT_THREAD,
    interactions.ChannelType.PUBLIC_THREAD,
    interactions.ChannelType.PRIVATE_THREAD,
)
# Discord error codes: unknown channel, unknown message, channel without messages (forum)
message_not_here_codes = (10003, 10008, 50008)


@bot.event
async def on_message_create(message: interactions.Message):
    await moderate(message)


async def moderate(message) -> str:
    """Count the message or, if the quota is used up, remove it. Returns what was done."""
    rules = [rule for rule in moderation_rules
             if rule.matches_message(message.author.id, message.author.username, message.content or "")]
    if not rules:
        return "nothing to do: no rule matches its author and text"
    channel = await interactions.get(bot, interactions.Channel, object_id=int(message.channel_id))
    channel_ids = [int(channel.id)]
    if channel.type in thread_types:  # a rule for a channel also covers its threads and forum posts
        channel_ids.append(int(channel.parent_id))
    rules = [rule for rule in rules if any(channel_id in rule.channels for channel_id in channel_ids)]
    if not rules:
        return f"nothing to do: the author's rule doesn't cover {channel.mention}"
    month = message.timestamp.strftime("%Y-%m")
    message_id = str(message.id)
    rules = [rule for rule in rules if not moderation_quota.is_counted(rule, month, message_id)]
    if not rules:
        return "nothing to do: it was already counted"
    exceeded = moderation_quota.use(rules, month, message_id)
    if exceeded:
        return await remove_message(message, channel, exceeded)
    return "counted: " + ", ".join(
        f'{message.author.mention} ({message.author.username}) used "{rule.keyword}" '
        f"{moderation_quota.count(rule, month)} of "
        f"{rule.amount_per_month} times in {month}" for rule in rules)


async def find_message(guild_id, channel_id, message_id):
    """Discord can only look up a message within a channel. Without `channel_id`,
    search all moderated channels and their active threads. None if not found."""
    if channel_id:
        channel_ids = [channel_id]
    else:
        moderated = {channel_id for rule in moderation_rules for channel_id in rule.channels}
        threads = (await bot._http.list_active_threads(guild_id))["threads"]
        channel_ids = [
            message_id,  # the first message of a forum post has the same ID as the post
            *moderated,
            *(int(thread["id"]) for thread in threads if int(thread["parent_id"]) in moderated),
        ]
    error = None
    for channel_id in channel_ids:
        try:
            # not from the cache: the message may have been edited or deleted since
            return await interactions.get(bot, interactions.Message, parent_id=channel_id,
                                          object_id=message_id, force="http")
        except interactions.LibraryException as e:
            if e.code not in message_not_here_codes:
                error = e  # e.g. no access to this channel, it may still be in another one
    if error:
        raise error
    return None


async def remove_message(message, channel, rule) -> str:
    """Copy the message to the mod log, delete it, then tell the author why.
    If it can't be logged it is not deleted, so no deletion goes unrecorded.
    Returns what was done."""
    author = message.author
    reason = f'exceeded the monthly quota of {rule.amount_per_month} for "{rule.keyword}"'
    try:
        mod_log = await interactions.get(bot, interactions.Channel, object_id=mod_log_channel_id)
        # an embed fits the longest possible message (4000 chars) and never pings anyone
        await mod_log.send(embeds=interactions.Embed(
            title="Message deleted",
            description=message.content,
            fields=[
                interactions.EmbedField(name="User", value=f"{author.mention} ({author.username}, {author.id})"),
                interactions.EmbedField(name="Channel", value=channel.mention),
                interactions.EmbedField(name="Reason", value=reason),
            ],
        ))
        for attachment in message.attachments or []:
            await log_attachment(mod_log, attachment)
    except Exception as e:
        print(f"mod log failed, message {message.id} not deleted: {e}")
        return f"not deleted, writing to the mod log failed: {e}"

    try:
        await message.delete(reason=reason)
    except Exception as e:
        await mod_log.send(f"⚠️ The message above could not be deleted: {e}")
        return f"could not be deleted: {e}"

    try:
        quota_channels = ", ".join(f"<#{channel_id}>" for channel_id in rule.channels)
        await author.send(
            f"Your message in {channel.mention} was deleted because you {reason}. "
            f"The quota counts your posts in {quota_channels} and resets at the start of each month (UTC).")
    except Exception as e:  # e.g. the user doesn't accept DMs
        await mod_log.send(f"⚠️ {author.username} could not be informed by DM: {e}")
    return f"deleted: {author.mention} ({author.username}) {reason}"


async def log_attachment(mod_log, attachment):
    """Re-upload an attachment; its original URL dies together with the message."""
    try:
        if attachment.size > max_upload_bytes:
            raise ValueError("too large to copy")
        file = interactions.File(attachment.filename, fp=await attachment.download())
        await mod_log.send(files=file)
    except Exception as e:
        await mod_log.send(f"⚠️ Attachment `{attachment.filename}` ({attachment.size} bytes) not saved: {e}")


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
    await ctx.send(handle_faq(faq_list, key))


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
        # echo the entry exactly as /faq would render it, for a direct feedback loop
        await ctx.send(f"✅ updated `{key}` ({type}):\n" + handle_faq(faq_list, key))
    else:
        await ctx.send(f"failed to set `{key}` (reserved keyword)")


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




async def server_names(guild_id, user_ids) -> dict:
    """{user ID: name shown in the server} for all users that could be looked up."""
    names = {}
    for user_id in user_ids:
        try:
            member = await bot._http.get_member(guild_id, user_id)
        except Exception as e:  # e.g. the user left the server
            print(f"no server name for user {user_id}: {e}")
            continue
        user = member["user"]
        names[user_id] = member.get("nick") or user.get("global_name") or user["username"]
    return names


@bot.command(
    name="faq_moderate",
    description="Show the moderation rules and how often each was used this month.",
    default_member_permissions=interactions.Permissions.MANAGE_MESSAGES,
)
async def faq_moderate(ctx: interactions.CommandContext):
    if int(ctx.channel_id) != faq_bot_log_channel_id:
        await ctx.send(f"/faq_moderate only works in <#{faq_bot_log_channel_id}>", ephemeral=True)
        return
    if not moderation_rules:
        await ctx.send("no moderation rules defined")
        return
    await ctx.defer()  # looking up the names can take longer than the 3s Discord waits
    names = await server_names(int(ctx.guild_id), {rule.user_id for rule in moderation_rules if rule.user_id})
    month = datetime.now(timezone.utc).strftime("%Y-%m")
    for table in usage_tables(moderation_rules, names, moderation_quota, month):
        await ctx.send(table)


@bot.command(
    name="faq_moderate_inspect",
    description="Apply the moderation rules to a message the bot missed: count it or delete it.",
    options=[
        interactions.Option(
            name="message_id",
            description="ID or link of the message",
            type=interactions.OptionType.STRING,
            required=True,
        ),
    ],
    default_member_permissions=interactions.Permissions.MANAGE_MESSAGES,
)
async def faq_moderate_inspect(ctx: interactions.CommandContext, message_id: str):
    if not moderation_rules:
        await ctx.send("no moderation rules defined", ephemeral=True)
        return
    reference = parse_message_reference(message_id)
    if not reference:
        await ctx.send("that is not a message ID or link", ephemeral=True)
        return
    await ctx.defer(ephemeral=True)  # searching can take longer than the 3s Discord waits
    try:
        message = await find_message(int(ctx.guild_id), *reference)
        result = await moderate(message) if message else (
            "message not found in the moderated channels. If it is in an archived thread, use its link instead")
    except interactions.LibraryException as e:
        result = f"failed: {e}"
    await ctx.send(result, ephemeral=True)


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
