---
name: aurora-lighting
description: Use for user-requested soft glow, atmospheric color fields, or aurora-like lighting behind oxDesktop content.
---

# Atmospheric glow and lighting

Read `.agents/skills/qt-ui-ux/SKILL.md` first. The source is a Web/SwiftUI/Flutter style guide; use its visual principles only.

- Keep luminous color behind content and out of dense reading areas. The glow must not lower text or control contrast.
- Use a small number of low-frequency color fields tied to the app palette. Avoid unrelated neon colors and large decorative blobs.
- Keep movement slow only when it serves a user-requested ambient effect. Prefer static gradients for normal menus and settings.
- Check fill bounds, clipping, and frame cost on the actual Qt renderer. Blur large areas only after profiling; provide a static fallback.
- Avoid repeated infinite animations, especially when a panel is hidden or minimized.

Reference: https://github.com/sickn33/agentic-awesome-skills/blob/a01463c8bbe23bf7a91ae901ae70a11ca6c1a268/plugins/agentic-awesome-skills-claude/skills/design-it/aurora-ui/SKILL.md
