---
name: liquid-glass
description: Use only when the user explicitly requests Liquid Glass, glass-like translucency, refraction, or frosted surfaces for oxDesktop.
---

# Liquid Glass reference for Qt

Read `.agents/skills/qt-ui-ux/SKILL.md` first. Treat Liquid Glass as a visual reference, not a requirement to add a web SVG filter or a new renderer.

- Keep glass to a small number of meaningful surfaces such as a floating control group or transient pane. Keep the main content readable and the hierarchy stable.
- Test translucency over varied backgrounds in light and dark themes. Contrast must hold after blur; do not let the effect carry status or meaning.
- Prefer the existing compositor/backdrop facilities. Verify support and GPU cost on the app's real platforms before choosing live blur or refraction.
- Use a non-glass fallback with the same interaction, semantics, and hierarchy when the platform cannot render the effect.
- Keep refraction near the edge. Reduce it when labels or controls smear. Avoid expensive full-window effects.
- Do not copy browser-specific SVG filters, CSS backdrop-filter code, or iOS APIs into Qt.

Reference: https://github.com/deepika-builds/liquid-glass/blob/98ed97bd99def529493fd37177228810f6422f6d/SKILL.md
