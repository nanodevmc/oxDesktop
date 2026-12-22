#include "oxdesk/oxdesk_changelog_parser.h"

#include <gtest/gtest.h>

using namespace Extera::Changelog;

TEST(Changelog, ParsesVersionsLanguagesAndSections) {
    const auto text = QStringLiteral(
        "7.5.3.1 (20.12.2026)\r\n"
        "Ru:\r\n- Первый пункт\r\n"
        "Добавлено:\r\n- Новый экран\r\n"
        "Исправлено:\r\n- Error\r\n"
        "En:\r\n- First item\r\n"
        "Added:\r\n- New screen\r\n"
        "Fixes:\r\n- Bug\r\n"
        "7.5.2 (01.12.2026)\r\nEn:\r\n- Older\r\n");
    const auto releases = ParseReleases(text, { .fallbackVersion = QStringLiteral("fallback") });
    ASSERT_EQ(releases.size(), 2U);
    EXPECT_EQ(releases[0].version, QStringLiteral("7.5.3.1"));
    EXPECT_EQ(releases[0].date, QDate(2026, 12, 20));
    ASSERT_EQ(releases[0].languages.size(), 2U);
    const auto &ru = releases[0].languages[0];
    const auto &en = releases[0].languages[1];
    EXPECT_EQ(ru.lang, QStringLiteral("ru"));
    EXPECT_EQ(en.lang, QStringLiteral("en"));
    ASSERT_EQ(ru.subblocks.size(), 2U);
    ASSERT_EQ(en.subblocks.size(), 2U);
    ASSERT_EQ(ru.miscItems.size(), 1U);
    ASSERT_EQ(ru.subblocks[0].items.size(), 1U);
    ASSERT_EQ(en.subblocks[1].items.size(), 1U);
    EXPECT_EQ(ru.miscItems[0], QStringLiteral("Первый пункт"));
    EXPECT_EQ(ru.subblocks[0].items[0], QStringLiteral("Новый экран"));
    EXPECT_EQ(en.subblocks[1].items[0], QStringLiteral("Bug"));
    EXPECT_EQ(releases[1].date, QDate(2026, 12, 1));
}

TEST(Changelog, UsesFallbackAndMergesRepeatedSections) {
    const auto releases = ParseReleases(
        QStringLiteral("En:\nAdded:\n- One\nFixes:\n- Two\nAdded:\n- Three\n"),
        { .fallbackVersion = QStringLiteral("7.0") });
    ASSERT_EQ(releases.size(), 1U);
    EXPECT_EQ(releases[0].version, QStringLiteral("7.0"));
    ASSERT_EQ(releases[0].languages.size(), 1U);
    const auto &sections = releases[0].languages[0].subblocks;
    ASSERT_EQ(sections.size(), 2U);
    ASSERT_EQ(sections[0].items.size(), 2U);
    EXPECT_EQ(sections[0].items[1], QStringLiteral("Three"));
}

TEST(Changelog, HandlesEmptyAndIncompleteInput) {
    EXPECT_TRUE(ParseReleases({}, {}).empty());
    EXPECT_TRUE(ParseReleases(QStringLiteral("<!-- ignored -->\n- orphan\n"), {}).empty());
    const auto releases = ParseReleases(QStringLiteral("7.2 (bad date)\nEn:\n- item"), {});
    ASSERT_EQ(releases.size(), 1U);
    EXPECT_FALSE(releases[0].date.isValid());
    ASSERT_EQ(releases[0].languages.size(), 1U);
    EXPECT_EQ(releases[0].languages[0].miscItems.at(0), QStringLiteral("item"));
}
