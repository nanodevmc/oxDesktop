---
name: qt-widgets-design
description: Use for Qt Widgets layout, panels, settings controls, custom painting, or UI component changes in oxDesktop.
---

# Qt Widgets design for oxDesktop

- Read the nearest `Ui::` component implementation and use established helpers before introducing raw Qt widgets or custom painting.
- Let layouts determine geometry. Use size hints, font metrics, and project spacing constants. Verify that translated text and high-DPI scaling do not clip.
- Prefer the existing model/view or list components for collections. Avoid constructing large numbers of child widgets for repeated content.
- Keep custom drawing limited to controls that need it. Use the app's palette/theme APIs and icon set; do not add one-off colors or duplicate icon assets.
- Keep state and persistence in the existing settings/model layer. Widgets display state and emit named actions; avoid hidden behavior based on child traversal or fragile event filters.
- Give icon-only controls a tooltip and accessible name. Use standard focus, keyboard, and activation behavior unless the surrounding oxDesktop component has an established alternative.
- Check pressed, hover, selected, disabled, focused, error, and loading states, not only the default appearance.

Source reference: https://github.com/bula173/LogViewer/blob/cc2f454e12de7c8ad188672c6543284abdedc730/.agents/skills/qt-widgets-ui-design/SKILL.md
