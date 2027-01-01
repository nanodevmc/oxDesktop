---
name: material3-system
description: Use when the user asks for Material Design 3/Material You visual direction, layout, components, tokens, or review in oxDesktop.
---

# Material 3 as a design system

Read `.agents/skills/qt-ui-ux/SKILL.md` first. Material 3 is a design reference here; oxDesktop remains a native Qt desktop app with its existing brand and widget system.

## Apply the system in order

1. Name the user's main task and what should catch the eye first.
2. Organize navigation, content, actions, and status before styling.
3. Choose an adaptive layout for the actual window. On wider windows reveal useful panes or detail instead of stretching a narrow layout.
4. Map Material semantic roles to existing oxDesktop theme roles. Keep color, type, spacing, shape, elevation, and motion consistent through semantic tokens; do not scatter literal values.
5. Choose a component by purpose and behavior, then find the closest existing oxDesktop component. Do not introduce a Material component library or APIs from Android/Web.
6. Define the needed states and recovery behavior: hover, focus, selected, disabled, busy, empty, and error.
7. Add only motion that explains a state or spatial relationship. Check contrast, keyboard behavior, scaling, and translated text.

## Material restraint

- Material is not just rounded rectangles, pastel colors, and shadows. Use hierarchy, component semantics, states, and adaptive layout.
- Keep routine settings and dense productivity surfaces calm. Use expressive emphasis only where it improves recognition or action priority.
- Use cards only when a group needs containment. Keep destructive actions distinct and secondary actions visually quieter.
- Explain any intentional departure from Material when it helps preserve the oxDesktop product identity or desktop conventions.

## Review gate

Before calling a Material-inspired screen ready, verify the task hierarchy, control semantics, token consistency, resize behavior, all relevant states, accessibility, and the rendered screen in light and dark themes.

Reference: https://github.com/skydashnet/material-design-3-ui-skill/blob/82783f76de4a5b08a60421cae935cf8de7ca1ee8/SKILL.md
