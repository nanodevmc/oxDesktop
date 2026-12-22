#include "oxdesk/oxdesk_companion_profile.h"

#include <QtCore/QJsonDocument>
#include <QtCore/QJsonObject>
#include <gtest/gtest.h>

using namespace Extera;

TEST(CompanionRules, ChecksAllBadgeLimitsAndDefaults) {
    for (const auto kind : { BadgeKind::Owner, BadgeKind::Developer, BadgeKind::Official,
            BadgeKind::Extera, BadgeKind::Bughelper, BadgeKind::Donor,
            BadgeKind::Custom, BadgeKind::Trusted }) {
        const auto limits = CompanionLimitsForBadge(kind);
        EXPECT_TRUE(CompanionAllowed(kind, CompanionForBadge(kind)));
        EXPECT_FALSE(CompanionRole(kind).isEmpty());
        for (auto model = -1; model <= kCompanionModelCount; ++model) {
            for (auto outfit = -1; outfit <= kCompanionOutfitCount; ++outfit) {
                for (auto palette = -1; palette <= kCompanionPaletteCount; ++palette) {
                    auto appearance = CompanionAppearance{ model, outfit, palette };
                    const auto expected = model >= 0 && model < limits.models
                        && outfit >= 0 && outfit < limits.outfits
                        && palette >= 0 && palette < limits.palettes;
                    EXPECT_EQ(CompanionAllowed(kind, appearance), expected)
                        << int(kind) << ' ' << model << ' ' << outfit << ' ' << palette;
                }
            }
        }
        auto appearance = CompanionForBadge(kind);
        for (const auto color : { -2, -1, 0, 0xffffff, 0x1000000 }) {
            appearance.customColor = color;
            EXPECT_EQ(CompanionAllowed(kind, appearance),
                color == -1 || (limits.customColor && color >= 0 && color <= 0xffffff));
        }
    }
    EXPECT_FALSE(CompanionAllowed(BadgeKind::None, {}));
}

TEST(CompanionProfile, ValidatesIdentityRoleAndAppearance) {
    auto data = QJsonObject{
        { QStringLiteral("version"), 1 },
        { QStringLiteral("id"), QStringLiteral("42") },
        { QStringLiteral("role"), QStringLiteral("owner") },
        { QStringLiteral("appearance"), QJsonObject{
            { QStringLiteral("model"), 1 }, { QStringLiteral("outfit"), 2 },
            { QStringLiteral("palette"), 3 }, { QStringLiteral("color"), -1 },
            { QStringLiteral("motion"), true }, { QStringLiteral("size"), 1 },
        }},
    };
    const auto encode = [&] { return QJsonDocument(data).toJson(QJsonDocument::Compact); };
    auto appearance = CompanionAppearance();
    ASSERT_TRUE(ValidCompanionFile(encode(), 42));
    ASSERT_TRUE(ReadAppearance(encode(), 42, BadgeKind::Owner, appearance));
    EXPECT_EQ(appearance.model, 1);
    EXPECT_FALSE(ReadAppearance(encode(), 43, BadgeKind::Owner, appearance));
    EXPECT_FALSE(ReadAppearance(encode(), 42, BadgeKind::Donor, appearance));
    auto invalid = data.value(QStringLiteral("appearance")).toObject();
    invalid.insert(QStringLiteral("model"), 99);
    data.insert(QStringLiteral("appearance"), invalid);
    EXPECT_FALSE(ReadAppearance(encode(), 42, BadgeKind::Owner, appearance));
    EXPECT_FALSE(ValidCompanionFile(QByteArray(kMaxProfileBytes + 1, 'x'), 42));
}

TEST(CompanionProfile, MatchesGitBlobHash) {
    EXPECT_EQ(GitBlobHash({}), QByteArray("e69de29bb2d1d6434b8b29ae775ad8c2e48c5391"));
    EXPECT_NE(GitBlobHash("a"), GitBlobHash("b"));
}
