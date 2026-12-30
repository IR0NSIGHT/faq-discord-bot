# FAQ BOT
## prerequisites:
bot token in file ./key

GitHub token in file ./git_token (fine-grained PAT with Contents: write on
IR0NSIGHT/faq-discord-bot).

## faq.json syncing:
- The bot commits and pushes faq.json to origin/master right after every edit
  (faq_set / faq_del / faq_key), plus on /faq_stop. This keeps local and remote
  in sync so there is nothing unpushed to lose and merge conflicts stay rare.
- Once a day it also checks origin/master: if the remote moved ahead (e.g.
  faq.json edited directly on GitHub) it exits so ferox_startup.sh restarts it
  and picks up the update. If local and remote have diverged it stays running
  instead of discarding local edits.
- ferox_startup.sh updates with 'git merge --ff-only' (not 'git reset --hard'),
  so a restart never throws away local faq.json changes; a genuine divergence is
  kept for manual resolution.

## startup/shutdown messages:
Set log_channel_id in main.py to a channel ID (int) and the bot posts on startup
(once), on /faq_stop, and when it restarts to pick up a remote update. Leave it
None to disable. The bot needs send permission in that channel. Get the ID via
Discord Developer Mode -> right-click channel -> Copy Channel ID.

## moderation (keyword quotas):
Create moderator.json next to main.py to limit how often a user may mention a
keyword in a channel per month:

    [
        {
            "username": "some_username",
            "user_id": "123456789012345678",
            "channel_name": "showcase",
            "channel_id": "474511280212803584",
            "keyword": "massif",
            "amount_per_month": 1
        }
    ]

- username: the user's Discord username (not the display name).
- user_id: optional but recommended, usernames can be changed. If present, only
  the ID identifies the user and username is just for readability.
- channel_name: for readability only, channel_id decides.
- channel_id: ID of the channel. Threads and forum posts inside it count too.
  Each channel needs its own rule and has its own quota.
- keyword: matched anywhere in the message text, ignoring case ("massif" also
  matches "Massifs"). One message counts once, however often it says the keyword.
- amount_per_month: messages allowed per calendar month (UTC); 0 forbids the keyword.

Channel IDs:

| channel       | ID                  |
|---------------|---------------------|
| showcase      | 474511280212803584  |
| showcase-talk | 943578707635871864  |
| bot-test      | 982011890387529769  |
| mod-log       | 1287738764445356084 |

Further messages are copied to the mod log (mod_log_channel_id in main.py) with
the reason, deleted, and the user is informed by DM. If the mod log can't be
written, the message is not deleted. Edits to existing messages are not checked.

/faq_moderate (needs Manage Messages) lists every rule with its limit and the
number of allowed messages so far this month. Only the caller sees the reply.

Rules are read at startup, so restart the bot (/faq_stop) after changing them. An
invalid moderator.json stops the bot from starting and prints the faulty rule.
moderator.json is not committed because this repo is public: create it on the
server like ./key. Usage is kept in moderation_state.json.

Required before adding rules:
- Discord Developer Portal -> Bot -> enable "Message Content Intent". With rules
  but without this intent the bot can't connect at all, including /faq.
- View Channel and Manage Messages in the moderated channels.
- View Channel, Send Messages, Embed Links and Attach Files in the mod log.

## testing search locally (no Discord):
faq_core.py holds the Discord-independent search/format logic used by the bot.
faq_cli.py queries it from the terminal:

    python faq_cli.py <query>        # what /faq would reply
    python faq_cli.py -s <query>     # ranked search scores
    python faq_cli.py                # interactive (?<query> shows scores, 'list', Ctrl-C)

## startup:
Local: pip install -r requirements.txt && python main.py

Server (ferox): ferox_startup.sh (in this repo) updates the checkout and keeps
the bot running. Because a script cannot clone the repo it lives in, the panel
runs this one-line bootstrap once, which then hands off to the in-repo script:

    cd ~ && git clone https://github.com/IR0NSIGHT/faq-discord-bot.git 2>/dev/null; cd faq-discord-bot && bash ferox_startup.sh

Restart from the panel to pick up changes to ferox_startup.sh itself.