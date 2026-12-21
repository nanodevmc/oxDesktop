#include "oxdesk/oxdesk_lyrics_parser.h"

#include <gtest/gtest.h>

using Extera::Lyrics::ParseLrc;

TEST(Lyrics, ParsesTimestampsAndFractionalSeconds) {
    const auto lines = ParseLrc(QStringLiteral("[01:02.34] first\r\n[00:03.125] second"));
    ASSERT_EQ(lines.size(), 2U);
    EXPECT_EQ(lines[0].timestampMs, 62340);
    EXPECT_EQ(lines[0].text, QStringLiteral("first"));
    EXPECT_EQ(lines[1].timestampMs, 3125);
    EXPECT_EQ(lines[1].text, QStringLiteral("second"));
}

TEST(Lyrics, SkipsMalformedAndPreservesEmptyLyrics) {
    const auto lines = ParseLrc(QStringLiteral("[ar:artist]\nnot a timestamp\n[00:00]"));
    ASSERT_EQ(lines.size(), 1U);
    EXPECT_EQ(lines[0].timestampMs, 0);
    EXPECT_TRUE(lines[0].text.isEmpty());
    EXPECT_TRUE(ParseLrc(QString()).empty());
}
