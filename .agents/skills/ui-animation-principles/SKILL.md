---
name: ui-animation-principles
description: Use when designing or reviewing Qt micro-interactions, panel transitions, loading feedback, and other UI motion.
---

# UI animation principles

Read `.agents/skills/qt-ui-ux/SKILL.md` first. Use the project's animation utilities and duration/easing conventions rather than copying CSS values.

- Give each animation a purpose: feedback, orientation, status, or relationship.
- Entering elements usually settle; exiting elements move away; in-place state changes should not imply navigation.
- Make duration proportional to the visual change while keeping routine input responsive.
- Avoid overshoot on dense settings, repeated toggles, and error states. Use spring or bounce only when the product tone and interaction benefit from it.
- Do not start a second animation over a stale first one. Stop, retarget, or replace it from the current rendered state.
- Keep text and controls legible during motion. Check input while the animation runs and keyboard navigation after it ends.
- Prefer a static or reduced-motion path when the user or system asks for less motion.

Reference: https://github.com/travisjneuman/.claude/blob/1aa83f114547de20cb649bed1a218b867d0ae9db/skills/ui-animation/SKILL.md
