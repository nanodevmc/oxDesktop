#include "extera/extera_regdate.h"

#include <gtest/gtest.h>

using namespace Extera::RegDate;

TEST(RegDate, UsesActualEmbeddedTableForKnownIds) {
    const auto first = Estimate(50);
    ASSERT_TRUE(first);
    EXPECT_EQ(first->year, 2013);
    EXPECT_EQ(first->month, 11);
    EXPECT_FALSE(first->approximate);
    const auto next = Estimate(3682227);
    ASSERT_TRUE(next);
    EXPECT_EQ(next->year, 2014);
    EXPECT_EQ(next->month, 1);
    EXPECT_FALSE(next->approximate);
}

TEST(RegDate, InterpolatesAndClampsOutsideTheTable) {
    const auto between = Estimate(1000000);
    ASSERT_TRUE(between);
    EXPECT_TRUE(between->approximate);
    EXPECT_EQ(between->year, 2013);
    EXPECT_EQ(between->month, 12);
    const auto after = Estimate(20000000000ULL);
    ASSERT_TRUE(after);
    EXPECT_TRUE(after->approximate);
    EXPECT_GE(after->year, 2026);
    EXPECT_GE(after->month, 1);
    EXPECT_LE(after->month, 12);
}

TEST(RegDate, RejectsInvalidIdsAndFormatsValidDates) {
    EXPECT_FALSE(Estimate(0));
    EXPECT_FALSE(Estimate(20000000001ULL));
    EXPECT_TRUE(FormatEstimation(0).isEmpty());
    EXPECT_FALSE(FormatEstimation(50).isEmpty());
    EXPECT_TRUE(FormatEstimation(1000000).startsWith(QChar('~')));
}
