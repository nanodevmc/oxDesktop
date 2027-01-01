---
name: qt-accessibility
description: Use when adding or reviewing keyboard, focus, scaling, contrast, or accessible labels in Qt UI.
---

# Qt accessibility checks

- Make each interactive control understandable without color or icon shape alone; pair unfamiliar icons with a tooltip and accessible name.
- Keep tab order aligned with the visible reading order. Check visible focus, Enter/Space activation, Escape/close behavior, and keyboard access to menus and previews.
- Associate labels with their controls and expose dynamic state changes with meaningful accessible text where the framework supports it.
- Check system font and high-DPI scaling, long translations, and dark/light contrast. Disabled controls should remain legible and explain their state where needed.
- Keep animation from obscuring controls or delaying interaction. Ensure the final state is usable if animation is interrupted.
- Do not copy web ARIA patterns into Qt; use Qt's accessibility APIs and existing oxDesktop widget conventions.

Source reference: https://github.com/AbdallahxAhmed/Anime_studio/blob/HEAD/.agents/skills/qt-accessibility/SKILL.md
