---
name: qt-design-review
description: Use to review whether an oxDesktop Qt screen is coherent, legible, and complete before implementation or handoff.
---

# Qt design review

Review the whole user task, not only the changed widget.

- Can a user tell where they are, what the current setting means, and what to do next?
- Does the layout express the relationship between settings and preview, including which control drives which visible result?
- Are spacing, alignment, density, type hierarchy, and button emphasis consistent across the full screen?
- Are all important states represented: loading, empty, populated, changed, error, disabled, hover, focus, and narrow layout?
- Is motion explaining a transition, or is it decorative noise? Does it stay smooth when changes happen rapidly?
- Are labels concise and translated? Do long strings remain readable without truncation or overlap?
- Does the result match the user's reference and the surrounding oxDesktop/ExteraGram interface?

Return findings in priority order with the location, user impact, and a concrete correction. Separate functional defects from visual refinements. Never describe a review as complete without inspecting the rendered screen.

Source reference: https://github.com/rknall/claude-skills/blob/HEAD/ui-design-review/SKILL.md
