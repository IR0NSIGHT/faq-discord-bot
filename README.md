# FAQ BOT
## prerequisites:
bot token in file ./key

GitHub token in file ./git_token (fine-grained PAT with Contents: write on
IR0NSIGHT/faq-discord-bot). The bot commits and pushes faq.json to origin/master
once a day if it changed, and on /faq_stop.

## startup:
pip install -r requirements.txt && python main.py