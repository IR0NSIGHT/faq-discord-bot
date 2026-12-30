#!/bin/bash

# Startup script for the FAQ bot. Lives NEXT TO the faq-discord-bot folder:
#
#   /home/container/ferox_startup.sh      <- this file, started by the panel
#   /home/container/faq-discord-bot/      <- the git checkout
#
# Before every start of the bot (panel start, /faq_stop, crash, daily update
# check) it updates the checkout from origin/master:
#   - *.json files are the bot's memory: the server's version always stays.
#   - everything else (code) is overwritten by the version from origin.
# Changes to tracked json files are committed locally, so git keeps their history.
#
# The copy in the repo is only the master copy: after changing it, upload it to
# /home/container again.

export GIT_TERMINAL_PROMPT=0   # fail instead of waiting forever for a login

min_delay=5
max_delay=900      # crash loops must stay far below Discord's 1000 logins per day
healthy_after=600  # seconds of uptime after which a restart counts as normal

cd "$(dirname "$0")" || exit 1
[ -d faq-discord-bot/.git ] || git clone https://github.com/IR0NSIGHT/faq-discord-bot.git || exit 1
cd faq-discord-bot || exit 1

bot_git() {
    git -c user.name=faq-bot -c user.email=faq-bot@users.noreply.github.com "$@"
}

commit_json() {
    git ls-files -z --deleted | xargs -0 -r git checkout -q --   # restore missing files
    git diff --quiet HEAD -- '*.json' || bot_git commit -q -m "auto-update json" -- '*.json'
}

# Prints the id of a tree with the code of origin/master and the json files of this server.
combined_tree() (
    local_json=$(git ls-files -s -- '*.json')
    export GIT_INDEX_FILE=.git/update-index   # leaves the real index and all files untouched
    rm -f "$GIT_INDEX_FILE"
    git read-tree origin/master
    echo "$local_json" | git update-index --index-info
    # json files that are new in origin but already exist here untracked
    git ls-files -z -- '*.json' | while IFS= read -r -d '' file; do
        if [ -e "$file" ]; then git add -f -- "$file"; fi
    done
    git write-tree
)

update() {
    commit_json
    git fetch -q origin master || { echo "UPDATE FAILED: cannot reach origin, starting the current version"; return; }
    git merge-base --is-ancestor origin/master HEAD && return   # nothing new

    tree=$(combined_tree) || { echo "UPDATE FAILED: starting the current version"; return; }
    if git merge-base --is-ancestor HEAD origin/master && [ "$tree" = "$(git rev-parse 'origin/master^{tree}')" ]; then
        new=origin/master
    else
        new=$(bot_git commit-tree "$tree" -p HEAD -p origin/master -m "Update code from origin, keep local json")
    fi
    git reset -q --hard "$new"
}

trap 'kill "$child" 2>/dev/null; exit 0' INT TERM   # let the panel's stop button work

# Clean up in case the server was killed in the middle of a git command.
rm -f .git/index.lock .git/update-index.lock
git rebase --abort 2>/dev/null

delay=$min_delay
while true; do
    update
    python3 -m pip install -q -r requirements.txt || echo "pip failed, trying the installed packages"

    echo "Starting bot: $(git log -1 --format='%h %s')"
    started=$SECONDS
    python3 -u main.py & child=$!
    wait "$child"
    code=$?

    if (( SECONDS - started >= healthy_after )); then delay=$min_delay; fi
    echo "Bot exited with code $code, restarting in ${delay}s"
    sleep "$delay" & child=$!
    wait "$child"
    delay=$(( delay * 2 < max_delay ? delay * 2 : max_delay ))
done
