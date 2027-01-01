---
name: qt-workflow-ux
description: Use when planning or reviewing multi-step Qt settings, side panels, navigation, or previews in oxDesktop.
---

# Qt workflow UX

- Before styling, map every screen element to one role: navigation, content, action, or status. Split elements that mix roles.
- For a large settings area, keep the section list stable and put the selected section's controls in a clearly connected content pane. Keep the preview beside the controls whose effect it demonstrates.
- Make the selected section obvious without relying on accent color alone. A selection is navigation state, not a primary action.
- For each section, show a title, concise explanation, controls, then related actions. Put destructive actions apart from ordinary actions.
- Keep common controls visible. Put only genuinely advanced options behind disclosure, and summarize their effect when collapsed.
- Show loading, success, and recoverable errors near the action or setting that caused them. Do not use a modal for routine status.
- Animate a panel only when the motion explains where it came from or what changed. Keep the panel attached to its parent geometry and cancel stale animation callbacks.
- Preserve edited values while switching sections and closing/reopening the panel.

Source reference: https://github.com/ebelo/qfit/blob/c5d3f32b421c6dadb8846a9412455bf9ef71fc5e/skills/qt-workflow-ux/SKILL.md
