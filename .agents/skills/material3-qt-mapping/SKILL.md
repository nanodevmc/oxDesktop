---
name: material3-qt-mapping
description: Use to translate Material 3 layout and component ideas into the existing oxDesktop Qt/C++ UI without adding QML or Android/Web dependencies.
---

# Material 3 ideas in Qt desktop UI

Read `.agents/skills/qt-ui-ux/SKILL.md` first. This is a mapping guide, not an instruction to add QmlMaterial or migrate the current renderer.

## Map intent, not implementation

- Material scaffold → existing oxDesktop window/page shell and navigation components.
- Navigation rail or supporting pane → existing sidebar/list-detail layout when it fits the screen.
- Material list/card → the closest established oxDesktop list row, section, or grouped panel.
- Material dialog/sheet → existing dialog, overlay, or right-side pane based on task scope and interaction frequency.
- Material switch/slider/text field → existing setting control with the same stored value and signal path.
- Semantic color role → the closest existing theme token; keep readable foreground/background pairs.
- Material motion pattern → the project's Qt animation utilities and lifecycle. Never bring in CSS, Compose, or QML animation code.

## Desktop checks

- Consider mouse, keyboard, hover, focus, resizing, scrolling, and long localized strings.
- For wide settings surfaces, use list-detail or a supporting pane only when it adds useful context. Keep the preview attached to the setting that drives it.
- Avoid mobile-only touch sizing or bottom navigation when they do not fit desktop behavior.
- Compare multiple suitable component patterns against official Material guidance before recommending one.

Reference: https://github.com/BadKiko/Arachnel/blob/94992c9827b17939b335ba73ba72ef7659255dc2/.cursor/skills/material3-qml-ui/SKILL.md
