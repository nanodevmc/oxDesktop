# Badge companions

The client includes 15 procedural 3D companions, eight outfits, nine colors,
size and motion controls. Custom RGB colors are available to eligible badge
roles. Companions appear in the profile header for eligible oxDesktop badges.
Open the badge information dialog to configure your companion. Click a
companion in a profile to open its interactive preview. Click or press
Space in the preview to greet it, and drag horizontally to rotate it.
Animated companions look around, blink and occasionally wave. Birds and
dragons flap both arms, while rabbits and frogs hop. Motion can be disabled
in the companion settings.

Published appearances live in the client repository's `main` branch, one
`companions/<Telegram user ID>.json` file per user. The client checks the ID,
badge role and allowed settings before displaying an appearance. Visible
profiles refresh every 30 seconds with ETags. The current view retains its
last appearance if a refresh fails.

## Bot integration

The separate [oxDesktop bot](https://github.com/nanodevmc/oxDesktop_bot)
handles client start links and `/customize`. Users can reset their appearance
with `/reset_companion`. Administrators can edit companions and badges through
the bot's `/admin` panel.

The bot takes the user ID from the private Telegram conversation, checks the
badge registry and validates each change before publishing it. Keep the GitHub
write token on the bot server. See the bot repository's
[Pterodactyl guide](https://github.com/nanodevmc/oxDesktop_bot/blob/main/bot/pterodactyl/README.md)
for deployment and environment settings.

## Android previews

The 15 `.glb` files in this directory are self-contained models with Idle and
Wave clips. Open them in a glTF 2.0 viewer on Android. The existing
[Filion releases](https://github.com/qtremors/filion/releases/latest) provide
an Android viewer.

Regenerate the files from the same model geometry with
`node tools/companions/export_models.mjs`. Run the tests with
`python -B -m unittest discover -s tools/companions -p "test_*.py"`.
