#include "oxdesk/oxdesk_update_version.h"

#include <gtest/gtest.h>

using Extera::Update::ParseVersion;

TEST(Version, ParsesReleaseTags) {
    EXPECT_EQ(ParseVersion(QStringLiteral("v7.5.4.1")), (std::vector<int>{7, 5, 4, 1}));
    EXPECT_EQ(ParseVersion(QStringLiteral("V2.4-beta")), (std::vector<int>{2, 4, 0, 0}));
    EXPECT_EQ(ParseVersion(QStringLiteral("1.2 (build 4)")), (std::vector<int>{1, 2, 0, 0}));
}

TEST(Version, HandlesMissingAndExtraParts) {
    EXPECT_EQ(ParseVersion(QString()), (std::vector<int>{0, 0, 0, 0}));
    EXPECT_EQ(ParseVersion(QStringLiteral("1..3")), (std::vector<int>{1, 3, 0, 0}));
    EXPECT_EQ(ParseVersion(QStringLiteral("1.2.3.4.5")), (std::vector<int>{1, 2, 3, 4, 5}));
}
