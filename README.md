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