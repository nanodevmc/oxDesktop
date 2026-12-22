#pragma once

#include "oxdesk/oxdesk_badge_kind.h"

#include <QtCore/QString>

namespace Extera {

inline constexpr auto kCompanionModelCount = 15;
inline constexpr auto kCompanionOutfitCount = 8;
inline constexpr auto kCompanionPaletteCount = 9;

struct CompanionAppearance {
	int model = 0;
	int outfit = 1;
	int palette = 0;
	int customColor = -1;
	bool motion = true;
	int size = 1;
};

struct CompanionLimits {
	int models = 0;
	int outfits = 0;
	int palettes = 0;
	bool customColor = false;
};

[[nodiscard]] CompanionAppearance CompanionForBadge(BadgeKind kind);
[[nodiscard]] CompanionLimits CompanionLimitsForBadge(BadgeKind kind);
[[nodiscard]] QString CompanionRole(BadgeKind kind);
[[nodiscard]] bool CompanionAllowed(BadgeKind kind, const CompanionAppearance &value);

} // namespace Extera
