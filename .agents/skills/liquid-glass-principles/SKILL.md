---
name: liquid-glass-principles
description: Use when reviewing translucent surfaces, blur, contrast, adaptive color, and Liquid Glass-inspired styling.
---

# Translucency and Liquid Glass principles

Read `.agents/skills/qt-ui-ux/SKILL.md` first. Apple HIG is a reference for restraint and legibility; Apple colors, SwiftUI APIs, sizes, and platform rules do not automatically apply to oxDesktop.

- Use translucency to show layering or spatial attachment, never as decoration over every panel.
- Keep foreground text and controls legible across both light and dark backdrops. Test actual rendered samples, not only the source color.
- Preserve a solid or sufficiently opaque fallback for high-contrast themes, unsupported compositors, and expensive rendering paths.
- Derive custom colors from oxDesktop theme roles and check palette changes. Avoid fixed glass tints that break with another theme.
- Avoid unsupported numeric claims about Apple specifications. Verify current HIG details from Apple before stating them as requirements.
- Motion may connect a surface to its origin, but it must not delay or obstruct input.

Reference: https://github.com/CamilleScholtz/swmpc/blob/d7d9c09e14857321a118db1c5170c2a0aa112ef4/.agents/skills/apple-hig/SKILL.md
