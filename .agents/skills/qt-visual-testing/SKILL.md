---
name: qt-visual-testing
description: Use to verify rendered Qt UI changes with real screenshots and interaction checks.
---

# Qt visual testing

1. Build and launch the actual affected app or UI test target in an isolated run directory.
2. Capture the real widget or window after the event loop settles. Capture before and after key interactions.
3. Inspect screenshots for alignment, clipping, blank regions, overlays, theme contrast, and animation end state.
4. Exercise keyboard and pointer input. For settings previews, test toggling, changing values repeatedly, switching sections, and reopening the panel.
5. Compare screenshots at a normal size and at least one constrained size. Include light/dark themes where supported.
6. Keep screenshots and logs outside source folders. Report exact evidence and any state that could not be tested.

Do not assume a PySide-specific capture helper applies to this C++ application. Use the repository's build, test, and capture facilities.

Source reference: https://github.com/talmolab/sleap/blob/c62a4244c7a78cd62f01e54acd412aaec57c8dc9/.claude/skills/qt-testing/SKILL.md
