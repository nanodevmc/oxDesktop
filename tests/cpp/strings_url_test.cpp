#include "extera/extera_strings_parser.h"
#include "extera/extera_url_cleaner.h"

#include <gtest/gtest.h>

using namespace Extera;

TEST(StringsParser, ReadsCommentsEscapesAndUnicode) {
    const auto pairs = ParseStringsContent(R"(
// heading
"key" = "line\nnext";
"unicode" = "\u0041\uD83D\uDE00";
/* comment */ "quoted" = "a\"b";
)");
    ASSERT_EQ(pairs.size(), 3U);
    EXPECT_EQ(pairs[0].second, QByteArray("line\nnext"));
    EXPECT_EQ(pairs[1].second, QByteArray::fromHex("41f09f9880"));
    EXPECT_EQ(pairs[2].second, QByteArray("a\"b"));
}

TEST(StringsParser, HandlesTruncatedInputWithoutReadingPastEnd) {
    const auto data = QByteArray(R"("key" = "\uD83D\uDE00";)");
    for (auto size = 0; size <= data.size(); ++size) {
        const auto result = ParseStringsContent(data.left(size));
        EXPECT_LE(result.size(), size_t(size));
    }
}

TEST(UrlCleaner, RemovesTrackingAndPreservesApplicationParameters) {
    EXPECT_EQ(CleanUrl(QStringLiteral("https://example.org/a?x=1&utm_source=test&FBCLID=abc#part")),
        QStringLiteral("https://example.org/a?x=1#part"));
    EXPECT_EQ(CleanUrl(QStringLiteral("https://example.org/a?si=abc")),
        QStringLiteral("https://example.org/a"));
    EXPECT_EQ(CleanUrl(QStringLiteral("plain text")), QStringLiteral("plain text"));
}

TEST(UrlCleaner, CleansMultipleLinksWithoutChangingOtherText) {
    const auto input = QStringLiteral("A https://a.example/?utm_source=x B https://b.example/?x=2&ref=z end");
    const auto result = CleanTextUrls(input);
    EXPECT_EQ(result, QStringLiteral("A https://a.example/ B https://b.example/?x=2 end"));
    EXPECT_EQ(CleanTextUrls(result), result);
}
