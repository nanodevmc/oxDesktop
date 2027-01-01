---
name: material-expressive-components
description: Use as a component and visual-polish reference when Material 3 Expressive is explicitly requested.
---

# Material Expressive component judgment

Read `.agents/skills/material3-system/SKILL.md` and `.agents/skills/qt-ui-ux/SKILL.md` first. The reference describes Android Compose; do not port Compose APIs or its app-specific components.

- Prefer the closest existing oxDesktop component and preserve its behavior. Do not invent wrappers for every control.
- Keep visual emphasis tied to meaning: role-based color, readable type hierarchy, purposeful shapes, and an unmistakable primary action.
- Apply expressive treatment to a few high-value moments. Avoid turning a settings page into a marketing screen.
- Make waiting and errors visible close to the operation, and update previews in place rather than opening a second transient window.
- Preserve localized strings, dark/light themes, keyboard and pointer use, and adaptive desktop layout.

Reference: https://github.com/realhasanshoaib/material-ui-skill/blob/233c86cf240a282f74ecad34ea75c4d286257fd1/material-ui/SKILL.md
