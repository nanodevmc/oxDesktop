---
name: qt-ui-enforcement
description: Use as a strict review gate for Qt/C++ UI changes before reporting them done.
---

# Qt UI enforcement gate

Request changes when any of these is true:

- The screen's navigation, primary action, or current state is unclear.
- Controls do not update the model, or the preview does not reflect the current model value.
- A visible control has no effect, an action appears twice, or opening a setting unexpectedly opens a preview.
- The panel clips, jumps, flickers, leaves unexplained blank space, or loses edits during navigation.
- Keyboard focus, translated labels, long text, loading/empty/error states, or theme contrast are broken.
- The change edits upstream implementation rather than the oxdesk/extera feature area, except for a minimal integration hook.
- Only a build result is supplied for a visual change; a screenshot and interaction evidence are missing.

Review the running screen at normal and narrow sizes. Test repeated and rapid interactions, not only the happy path. Record each finding with the exact control/state, observed result, expected result, and severity. Do not approve unresolved visual or interaction defects as polish issues.

Source reference: https://github.com/ebelo/qfit/blob/c5d3f32b421c6dadb8846a9412455bf9ef71fc5e/skills/qt-ui-enforcement/SKILL.md
