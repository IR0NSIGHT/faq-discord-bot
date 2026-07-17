# FAQ BOT
## prerequisites:
bot token in file ./key

GitHub token in file ./git_token (fine-grained PAT with Contents: write on
IR0NSIGHT/faq-discord-bot). The bot commits and pushes faq.json to origin/master
once a day if it changed, and on /faq_stop.

Once a day the bot also checks origin/master: after pushing its own changes, if
the remote has moved ahead (e.g. faq.json edited directly on GitHub) it exits so
ferox_startup.sh restarts it and picks up the update via git reset --hard. If
local and remote have diverged it stays running instead, to avoid losing local
edits.

## startup:
pip install -r requirements.txt && python main.py