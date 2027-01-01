---
name: ui-glints-shimmer
description: Use when the user explicitly requests glints, shimmer, highlights, sparkle, or a moving light sweep in an oxDesktop control.
---

# Glints and shimmer

Read `.agents/skills/qt-ui-ux/SKILL.md` first. Use this for a focused highlight treatment, not a general screen redesign.

- Pick one focal surface or action. A brief highlight should clarify emphasis, progress, or confirmation.
- Keep the base control readable and preserve its hover, pressed, focused, disabled, and selected states.
- Prefer a short, bounded sweep or a static specular highlight. Avoid endless shimmer on settings and ordinary content.
- Stop or finish the animation when the control leaves view, loses relevance, or is disabled. Rapid state changes must not stack stale animations.
- Respect reduced-motion behavior where available; use a static highlight or immediate state change.
- Treat web component examples as visual references only. Implement with the existing Qt painting and animation helpers.

Reference: https://github.com/majiayu000/claude-skill-registry-data/blob/19176a5f0a66c81cc30f64b7306853edcc4d57c2/design/inspira-ui/SKILL.md
