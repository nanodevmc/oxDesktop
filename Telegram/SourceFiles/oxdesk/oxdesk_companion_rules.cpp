#include "oxdesk/oxdesk_companion_rules.h"

namespace Extera {

CompanionAppearance CompanionForBadge(BadgeKind kind) {
	switch (kind) {
	case BadgeKind::Owner: return { 12, 4, 8 };
	case BadgeKind::Developer: return { 5, 6, 4 };
	case BadgeKind::Official: return { 9, 5, 3 };
	case BadgeKind::Extera: return { 0, 1, 3 };
	case BadgeKind::Bughelper: return { 11, 2, 2 };
	case BadgeKind::Donor: return { 2, 3, 4 };
	case BadgeKind::Custom: return { 1, 1, 3 };
	case BadgeKind::Trusted: return { 14, 3, 4 };
	case BadgeKind::None: return { 8, 0, 0 };
	}
	return {};
}

CompanionLimits CompanionLimitsForBadge(BadgeKind kind) {
	switch (kind) {
	case BadgeKind::Owner:
	case BadgeKind::Developer: return { 15, 8, 9, true };
	case BadgeKind::Official: return { 15, 7, 9, true };
	case BadgeKind::Extera: return { 12, 7, 9, true };
	case BadgeKind::Bughelper: return { 12, 5, 6, false };
	case BadgeKind::Donor: return { 5, 4, 5, false };
	case BadgeKind::Custom: return { 5, 3, 4, false };
	case BadgeKind::Trusted: return { 15, 4, 5, false };
	case BadgeKind::None: return {};
	}
	return {};
}

QString CompanionRole(BadgeKind kind) {
	switch (kind) {
	case BadgeKind::Owner: return QStringLiteral("owner");
	case BadgeKind::Developer: return QStringLiteral("developer");
	case BadgeKind::Official: return QStringLiteral("official");
	case BadgeKind::Extera: return QStringLiteral("extera");
	case BadgeKind::Bughelper: return QStringLiteral("bughelper");
	case BadgeKind::Donor: return QStringLiteral("donor");
	case BadgeKind::Custom: return QStringLiteral("custom");
	case BadgeKind::Trusted: return QStringLiteral("trusted");
	case BadgeKind::None: return {};
	}
	return {};
}

bool CompanionAllowed(BadgeKind kind, const CompanionAppearance &value) {
	const auto limits = CompanionLimitsForBadge(kind);
	return value.model >= 0 && value.model < limits.models
		&& value.outfit >= 0 && value.outfit < limits.outfits
		&& value.palette >= 0 && value.palette < limits.palettes
		&& (value.customColor == -1
			|| (limits.customColor
				&& value.customColor >= 0 && value.customColor <= 0xffffff))
		&& value.size >= 0 && value.size <= 2;
}

} // namespace Extera
