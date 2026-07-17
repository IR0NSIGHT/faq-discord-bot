#!/bin/bash

# Startup / run script for the FAQ bot. Lives in the repo so it is version
# controlled. It updates the checkout (fast-forward only, never discarding local
# faq.json edits) and then keeps the bot running, restarting it when it exits.
#
# The initial clone cannot live here (the repo must exist before this script
# does), so the server panel runs this ONE-LINE bootstrap instead:
#
#   cd ~ && git clone https://github.com/IR0NSIGHT/faq-discord-bot.git 2>/dev/null; \
#     cd faq-discord-bot && bash ferox_startup.sh
#
# Changes to THIS script only take effect after a manual restart from the panel
# (the already-running shell keeps using the old copy until then).

cd "$(dirname "$0")" || exit 1   # run from the repo root, wherever it was invoked from

echo "Running in '$(pwd)'"

git fetch --all
# Fast-forward to origin/master WITHOUT discarding local faq.json edits.
# (Was 'git reset --hard origin/master', which wiped unpushed local changes.)
# If it can't fast-forward (local truly diverged), keep local and log it instead.
git merge --ff-only origin/master || echo "Could not fast-forward (local diverged); keeping local faq.json for manual resolution."
git status

while true; do
 echo "Running bot"
 pip3 install --no-cache-dir -r requirements.txt && python3 main.py
 echo "Your Python script has exited. Restarting..."

 sleep 1  # Optional: add a delay before restarting
done

exit 1  # Return exit code 1 to indicate failure
