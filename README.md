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
- ferox_startup.sh updates from origin/master before every start. The json files
  are the bot's memory: the server's version always stays, so faq.json edits made
  on GitHub do not reach the running bot. All other files are overwritten by the
  version from origin. Changes to tracked json files are committed locally first.

## startup/shutdown messages:
Set log_channel_id in main.py to a channel ID (int) and the bot posts on startup
(once), on /faq_stop, and when it restarts to pick up a remote update. Leave it
None to disable. The bot needs send permission in that channel. Get the ID via
Discord Developer Mode -> right-click channel -> Copy Channel ID.

## moderation (keyword quotas):
Create moderator.json next to main.py to limit how often a user may mention a
keyword per month, counted across one or more channels:

    [
        {
            "username": "some_username",
            "user_id": "123456789012345678",
            "channels": [
                { "name": "showcase", "id": "474511280212803584" },
                { "name": "showcase-talk", "id": "943578707635871864" }
            ],
            "keyword": "massif",
            "amount_per_month": 1
        }
    ]

- username: the user's Discord username (not the display name).
- user_id: optional but recommended, usernames can be changed. If present, only
  the ID identifies the user and username is just for readability.
- channels: all of them share one quota. The id decides, the name is just for
  readability. Threads and forum posts inside a channel count too. Use one rule
  per user and keyword and list every channel there.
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
| faq-bot-log   | 1227256262928896032 |

Further messages are copied to the mod log (mod_log_channel_id in main.py) with
the reason, deleted, and the user is informed by DM. If the mod log can't be
written, the message is not deleted. Edits to existing messages are not checked
automatically, use /faq_moderate_inspect for them.

/faq_moderate (needs Manage Messages) lists every rule with its limit and the
number of allowed messages so far this month. It shows the user's current name in
the server ("-" if they left or the rule has no user_id) and the username from
moderator.json. Everyone in the channel sees the reply, so it only works in
faq-bot-log (faq_bot_log_channel_id in main.py).

/faq_moderate_inspect <message ID or link> (needs Manage Messages) applies the
rules to a message the bot missed, e.g. while it was offline. It counts for the
month it was posted in, or is deleted like any other if that quota is used up. A
message never counts twice. An ID is searched in all moderated channels and their
active threads; messages in archived threads need the link.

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

Server (ferox): upload ferox_startup.sh to /home/container, next to the
faq-discord-bot folder, and let the panel run:

    chmod +x ferox_startup.sh && ./ferox_startup.sh

It clones the repo if needed, updates it and keeps the bot running. After changing
ferox_startup.sh in the repo, upload it again.