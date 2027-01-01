---
name: material-motion
description: Use for Material-inspired transitions, micro-interactions, and state animations in oxDesktop.
---

# Material motion

Read `.agents/skills/qt-ui-ux/SKILL.md` first. Material motion is a vocabulary for explaining change; use the app's existing Qt animation framework and timing tokens.

- Identify the cause and result before animating: user input, status change, navigation, or spatial relationship.
- Keep content stable when the container moves. Use a fade-through for unrelated destinations and a shared/spatial transition only when the same object continues across views.
- Use motion to communicate entry, exit, hierarchy, or a state change. Do not add motion only to make a screen feel modern.
- Prefer one prominent animated element at a time. Avoid back-and-forth decorative travel and stacked animations.
- Ensure animations can be interrupted and reflect the newest model value. Rapid changes must not flash or reopen stale previews.
- Check reduced-motion, focus, and input timing. Render and inspect the final state as well as the transition.

Reference: https://github.com/tools-tech-support/material-design-reference/blob/4316caa823214506b19aa5e048a2884b60c4eaeb/SKILL.md
