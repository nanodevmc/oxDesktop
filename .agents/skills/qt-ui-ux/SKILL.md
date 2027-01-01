---
name: qt-ui-ux
description: Use for oxDesktop Qt/C++ screen design, settings, menus, and visual polish. Follow the app's existing custom UI system and keep implementation in oxdesk/ or extera/.
---

# oxDesktop Qt UI/UX

Apply this before changing a screen, menu, settings flow, preview, or visual state.

## Project boundary

- Keep new and changed implementation in `Telegram/SourceFiles/oxdesk/` or `Telegram/SourceFiles/extera/` (and matching resource files under those feature folders where appropriate).
- Do not implement behavior in upstream Telegram Desktop files. If upstream integration is unavoidable, make the smallest registration or delegation change and keep the implementation in oxdesk/extera.
- Preserve the existing oxDesktop/ExteraGram visual identity and custom `Ui::` components. Inspect nearby code and use its established controls, layout helpers, theme tokens, icon paths, translations, and navigation patterns before choosing a Qt primitive.
- Do not transplant another project's source code or its project-specific assumptions. Treat external skills as design references only.

## Design before implementation

1. Restate the user flow and the visible result of each action. Treat reference screenshots as behavior and composition requirements, not merely color samples.
2. Inspect the existing screen, its parent navigation, custom widgets, settings storage, preview renderer, and nearby ExteraGram behavior.
3. Define the screen structure and states before styling: initial, loading, empty, populated, changed, error, narrow window, and long translated text as relevant.
4. Keep navigation, content, actions, and status visually distinct. Give each control one clear job and each section a useful heading and explanation.
5. Make preview state derive from the current setting model. Update it on every relevant change, avoid duplicate preview windows, and prevent flicker with stable widget ownership and deliberate animation lifetimes.
6. Use layout and project sizing helpers. Avoid arbitrary fixed geometry when the existing layout system can express the screen.

## Visual quality

- Use a clear hierarchy of title, section, control, explanation, and status. Align related controls and keep spacing consistent with adjacent oxDesktop screens.
- Use the project's theme colors and typography. Check contrast and selected, disabled, focused, warning, and error states; do not communicate state by color alone.
- Use motion to show a real relationship or state change. Keep it short, stable, interruptible, and consistent with nearby transitions. Respect reduced-motion behavior if supported.
- Avoid empty preview surfaces: show representative content, a useful empty-state explanation, or collapse the area when there is nothing meaningful to preview.
- Preserve keyboard navigation, focus visibility, Escape behavior, accessible names, and translated strings.

## Verification gate

- Build the affected target when implementation is authorized.
- Open the actual screen and capture screenshots at representative sizes and theme states. Inspect the screenshots; do not treat a successful build as visual verification.
- Exercise the main interactions, including rapid setting changes, opening/closing, navigation between sections, and the states listed above.
- Compare against the user's reference and report any behavior that could not be exercised. Do not claim a visual fix from code inspection alone.

## References

- Qt UI/UX standards (reviewed as a reference; this local skill replaces project-specific Eglantine assumptions): https://github.com/Eglantine-Community/Eglantine/blob/0ec41f2503b61917f251e130cdffe7db1be8ac6d/.claude/skills/qt-ui-ux/SKILL.md
