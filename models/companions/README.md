# Badge companions

The client includes 15 procedural 3D companions, eight outfits, nine colors,
custom RGB colors where the badge permits them, size and motion controls.
Companions appear next to eligible oxDesktop badges in the profile header.
Click one for an interactive preview. Settings are available from the badge
information dialog.

Published appearances are stored in the `companion-data` branch, one
`companions/<Telegram user ID>.json` file per user. The client checks the ID,
current badge role and allowed settings before displaying a profile. Visible
profiles refresh every 30 seconds with ETags. Network failures retain the last
appearance for the lifetime of the view.

## Bot integration

The existing oxSup_bot server must integrate `CompanionBot.handle(update)`
from `bot.py` into its Telegram update dispatcher. Return immediately when it
returns true. Alternatively, run `python bot.py` with a dedicated Telegram bot
token. Do not start a second polling process for a bot already in use.

Set `TELEGRAM_BOT_TOKEN` and `GITHUB_TOKEN` in the server environment.
The GitHub token needs contents read/write access to this repository. Optional
`GITHUB_REPOSITORY` and `COMPANION_DATA_BRANCH` override the defaults
`nanodevmc/oxDesktop` and `companion-data`. Keep tokens on the server.
The client currently links to `oxsup_bot`; if using a dedicated bot, update
the link in `extera_companion.cpp` to its username.

The handler derives the user ID from the private Telegram update, looks up the
badge in `main/badges.json`, validates each change and commits the resulting
JSON to the data branch. Users can use /customize and /reset or edit through
the inline menu. A client-generated start link contains appearance values only.
The bot checks badge permissions again for every edit. Existing external
ExteraGram badges are ineligible unless registered in the oxDesktop registry.

## Android previews

The 15 `.glb` files in this directory are self-contained models with Idle and
Wave clips. Open them with [Filion for Android](https://github.com/qtremors/filion/releases/latest).
The universal APK supports multiple CPU architectures. Install only from the
official release and review Android's installation prompt.

Regenerate the files from the same model geometry with
`node tools/companions/export_models.mjs`. Run the tests with
`python -B -m unittest discover -s tools/companions -p "test_*.py"`.
