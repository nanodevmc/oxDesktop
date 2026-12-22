#include "extera/extera_lastseen_data.h"

#include <gtest/gtest.h>

#include <limits>

using namespace Extera::Lastseen;

TEST(Lastseen, AcceptsOnlyNewerValidObservations) {
    auto values = QMap<quint64, int>();
    EXPECT_FALSE(ObserveLastseen(values, 0, 10));
    EXPECT_FALSE(ObserveLastseen(values, 1, 0));
    ASSERT_TRUE(ObserveLastseen(values, 1, 10));
    EXPECT_FALSE(ObserveLastseen(values, 1, 9));
    EXPECT_FALSE(ObserveLastseen(values, 1, 10));
    EXPECT_TRUE(ObserveLastseen(values, 1, 11));
    EXPECT_EQ(values.value(1), 11);
}

TEST(Lastseen, RoundTripsAndRejectsMalformedEntries) {
    auto values = ReadLastseenValues(R"({"1":12,"18446744073709551615":30,"bad":20,"2":-1,"3":"9"})");
    ASSERT_EQ(values.size(), 2);
    EXPECT_EQ(values.value(1), 12);
    EXPECT_EQ(values.value(std::numeric_limits<quint64>::max()), 30);
    EXPECT_EQ(ReadLastseenValues(WriteLastseenValues(values)), values);
    EXPECT_TRUE(ReadLastseenValues("{").isEmpty());
    EXPECT_TRUE(ReadLastseenValues("[]").isEmpty());
}

TEST(Lastseen, RetainsMostRecentEntriesAtCapacity) {
    auto values = QMap<quint64, int>();
    for (auto i = 1; i <= kMaxLastseenEntries; ++i) {
        values.insert(i, i);
    }
    ASSERT_TRUE(ObserveLastseen(values, 99999, kMaxLastseenEntries + 1));
    EXPECT_EQ(values.size(), kMaxLastseenEntries);
    EXPECT_FALSE(values.contains(1));
    EXPECT_TRUE(values.contains(99999));
    EXPECT_TRUE(values.contains(kMaxLastseenEntries));
}
