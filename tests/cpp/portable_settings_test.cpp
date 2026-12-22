#include "oxdesk/oxdesk_portable_settings.h"

#include <QtCore/QJsonDocument>
#include <gtest/gtest.h>

using namespace Extera;

TEST(PortableSettings, ImportsLegacyAndVersionedSettings) {
    const auto legacy = QByteArray(R"({"hide_stories":true,"avatar_corners":14,"session":"secret"})");
    const auto wrapped = QByteArray(R"({"format":"oxDesktop-settings","version":1,"settings":{"hide_stories":true,"avatar_corners":14,"session":"secret"}})");
    const auto a = ReadPortableSettings(legacy);
    const auto b = ReadPortableSettings(wrapped);
    EXPECT_EQ(a, b);
    EXPECT_EQ(a.size(), 2);
    EXPECT_TRUE(a.value(QStringLiteral("hide_stories")).toBool());
    EXPECT_FALSE(a.contains(QStringLiteral("session")));
    EXPECT_EQ(ReadPortableSettings(QJsonDocument(a).toJson()), a);
}

TEST(PortableSettings, RejectsInvalidDocumentsAndValues) {
    for (const auto &data : {
        QByteArray(), QByteArray("{"), QByteArray("[]"),
        QByteArray(R"({"format":"other","version":1,"settings":{"hide_stories":true}})"),
        QByteArray(R"({"format":"oxDesktop-settings","version":2,"settings":{"hide_stories":true}})"),
        QByteArray(R"({"hide_stories":true,"avatar_corners":29})"),
        QByteArray(R"({"hide_stories":"true"})"),
        QByteArray(R"({"deleted_opacity":15})"),
        QByteArray(R"({"video_seek_step":7})"),
        QByteArray(kMaxPortableSettingsBytes + 1, ' ') + R"({"hide_stories":true})",
    }) {
        EXPECT_TRUE(ReadPortableSettings(data).isEmpty()) << data.left(120).toStdString();
    }
}

TEST(PortableSettings, EnforcesNumericBoundariesAndSteps) {
    for (auto value = -2; value <= 32; ++value) {
        const auto data = QJsonDocument(QJsonObject{
            { QStringLiteral("avatar_corners"), value }
        }).toJson();
        EXPECT_EQ(!ReadPortableSettings(data).isEmpty(), value >= 0 && value <= 28) << value;
    }
    for (auto value = -2; value <= 82; ++value) {
        const auto data = QJsonDocument(QJsonObject{
            { QStringLiteral("deleted_opacity"), value }
        }).toJson();
        EXPECT_EQ(!ReadPortableSettings(data).isEmpty(),
            value >= 0 && value <= 80 && value % 10 == 0) << value;
    }
}

TEST(PortableSettings, ExportDropsPrivateAndInvalidValues) {
    const auto selected = SelectPortableSettings(QJsonObject{
        { QStringLiteral("hide_stories"), false },
        { QStringLiteral("deleted_opacity"), 11 },
        { QStringLiteral("session"), QStringLiteral("private") },
    });
    ASSERT_EQ(selected.size(), 1);
    EXPECT_FALSE(selected.value(QStringLiteral("hide_stories")).toBool(true));
}
