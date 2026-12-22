#include "oxdesk/oxdesk_icon_pack_metadata.h"

#include <QtCore/QJsonDocument>
#include <gtest/gtest.h>

using namespace Extera::IconPacks;

TEST(PackMetadata, RoundTripsActiveIds) {
    const auto ids = QStringList{ QStringLiteral("alpha"), QStringLiteral("beta") };
    EXPECT_EQ(DecodeActivePacks(EncodeActivePacks(ids)), ids);
    EXPECT_TRUE(DecodeActivePacks(QStringLiteral("v2:alpha")).isEmpty());
    EXPECT_TRUE(DecodeActivePacks(EncodeActivePacks({})).isEmpty());
}

TEST(PackMetadata, ValidatesIdsAndImageExtensions) {
    EXPECT_TRUE(ValidPackId(QStringLiteral("sample-pack")));
    for (const auto &id : { "", "..", "../x", "a,b", "a/b", "CON", "C:\\x" }) {
        EXPECT_FALSE(ValidPackId(QString::fromUtf8(id))) << id;
    }
    EXPECT_FALSE(ValidPackId(QString(129, u'a')));
    for (const auto &path : { "a.PNG", "a.webp", "a.jpeg", "a.jpg", "a.svg" }) {
        EXPECT_TRUE(SupportedImagePath(QString::fromUtf8(path))) << path;
    }
    EXPECT_FALSE(SupportedImagePath(QStringLiteral("a.svg.exe")));
}

TEST(PackMetadata, ParsesAndNormalizesMappings) {
    auto parsed = ParsedPack();
    auto error = QString();
    ASSERT_TRUE(ParseMetadata(R"({"packName":" Pack ","packId":"pack","icons":{"ic_one":"img/A.svg","ic_two":"img/a.svg"}})", &parsed, &error)) << error.toStdString();
    EXPECT_EQ(parsed.info.name, QStringLiteral("Pack"));
    EXPECT_EQ(parsed.info.author, QStringLiteral("Unknown"));
    EXPECT_EQ(parsed.info.version, QStringLiteral("1.0"));
    EXPECT_EQ(parsed.icons.value(QStringLiteral("ic_one")), parsed.icons.value(QStringLiteral("ic_two")));
    EXPECT_EQ(parsed.info.resources.size(), 2);
}

TEST(PackMetadata, RejectsMalformedAndUnsafeMappings) {
    for (const auto &data : {
        QByteArray(), QByteArray("{"),
        QByteArray(R"({"packName":"x","packId":"../x","icons":{"a":"a.png"}})"),
        QByteArray(R"({"packName":"x","packId":"x","icons":{"a":"../a.png"}})"),
        QByteArray(R"({"packName":"x","packId":"x","icons":{"a":"a.exe"}})"),
        QByteArray(R"({"packName":"x","packId":"x","icons":{"a":"a.png","A":"b.png"}})"),
        QByteArray(R"({"packName":"x","packId":"x","icons":{"a":"a.png","a":"b.png"}})"),
        QByteArray(R"({"packName":"x","packId":"x","icons":{}})"),
        QByteArray(kMaxMetadataBytes + 1, ' '),
    }) {
        auto parsed = ParsedPack();
        auto error = QString();
        EXPECT_FALSE(ParseMetadata(data, &parsed, &error)) << data.left(120).toStdString();
        EXPECT_FALSE(error.isEmpty());
    }
}
