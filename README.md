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

## startup:
pip install -r requirements.txt && python main.py