#include "extera/extera_strings_parser.h"
#include "extera/extera_url_cleaner.h"
#include "oxdesk/oxdesk_companion_model.h"
#include "oxdesk/oxdesk_companion_profile.h"
#include "oxdesk/oxdesk_icon_pack_metadata.h"
#include "oxdesk/oxdesk_portable_settings.h"

#include <QtCore/QJsonDocument>
#include <QtCore/QJsonObject>
#include <QtGui/QImage>
#include <QtGui/QPainter>
#include <gtest/gtest.h>

#include <array>
#include <random>
#include <thread>
#include <vector>

using namespace Extera;

namespace {

QByteArray Bytes(std::mt19937 &random) {
    auto result = QByteArray(int(random() % 513), '\0');
    for (auto &byte : result) {
        byte = char(random() & 255);
    }
    return result;
}

TEST(ExtendedParsers, DeterministicMalformedInputs) {
    auto random = std::mt19937(0x584452);
    for (auto i = 0; i != 20000; ++i) {
        const auto bytes = Bytes(random);
        auto pack = IconPacks::ParsedPack();
        auto error = QString();
        if (IconPacks::ParseMetadata(bytes, &pack, &error)) {
            ASSERT_TRUE(IconPacks::ValidPackId(pack.info.id));
            ASSERT_FALSE(pack.icons.isEmpty());
            ASSERT_EQ(pack.info.resources, pack.icons.keys());
        }
        const auto settings = ReadPortableSettings(bytes);
        ASSERT_EQ(SelectPortableSettings(settings), settings);
        ASSERT_LE(ParseStringsContent(bytes).size(), size_t(bytes.size()));
        auto appearance = CompanionAppearance();
        if (ReadAppearance(bytes, 42, BadgeKind::Owner, appearance)) {
            ASSERT_TRUE(CompanionAllowed(BadgeKind::Owner, appearance));
        }
    }
}

TEST(ExtendedParsers, ConcurrentValidAndInvalidMetadata) {
    auto failures = std::array<int, 8>();
    auto workers = std::vector<std::thread>();
    for (auto worker = 0; worker != int(failures.size()); ++worker) {
        workers.emplace_back([&, worker] {
            auto random = std::mt19937(100 + worker);
            for (auto i = 0; i != 2000; ++i) {
                const auto id = QString::number(random());
                const auto json = QJsonDocument(QJsonObject{
                    { QStringLiteral("packId"), id },
                    { QStringLiteral("packName"), QStringLiteral("Pack") },
                    { QStringLiteral("icons"), QJsonObject{
                        { QStringLiteral("search"), QStringLiteral("icons/search.png") },
                    } },
                }).toJson(QJsonDocument::Compact);
                auto pack = IconPacks::ParsedPack();
                auto error = QString();
                if (!IconPacks::ParseMetadata(json, &pack, &error)
                    || pack.info.id != id || pack.icons.size() != 1) {
                    ++failures[worker];
                }
                const auto invalid = QByteArray("{\"packId\":\"../escape\",") + json;
                if (IconPacks::ParseMetadata(invalid, &pack, &error)) {
                    ++failures[worker];
                }
            }
        });
    }
    for (auto &worker : workers) {
        worker.join();
    }
    for (const auto count : failures) {
        EXPECT_EQ(count, 0);
    }
}

TEST(ExtendedParsers, UrlCleaningIsStableAcrossEncodedInputs) {
    auto random = std::mt19937(912);
    const auto parts = QStringLiteral("abcXYZ012%&=+_-/?:#");
    for (auto i = 0; i != 20000; ++i) {
        auto url = QStringLiteral("https://example.org/path?utm_source=x&value=");
        for (auto j = 0, count = int(random() % 30); j != count; ++j) {
            url += parts.at(random() % parts.size());
        }
        const auto cleaned = CleanUrl(url);
        ASSERT_TRUE(CleanUrl(cleaned) == cleaned) << url.toStdString()
            << " => " << cleaned.toStdString() << " => " << CleanUrl(cleaned).toStdString();
    }
}

TEST(ExtendedRender, AllModelsOutfitsAndPosesStayInsideTheirBounds) {
    for (auto model = 0; model != kCompanionModelCount; ++model) {
        for (auto outfit = 1; outfit <= kCompanionOutfitCount; ++outfit) {
            for (auto frame = 0; frame != 3; ++frame) {
                auto appearance = CompanionAppearance();
                appearance.model = model;
                appearance.outfit = outfit;
                appearance.palette = (model + outfit + frame) % kCompanionPaletteCount;
                auto renderer = CompanionModel();
                renderer.setAppearance(appearance);
                auto image = QImage(72, 72, QImage::Format_ARGB32_Premultiplied);
                image.fill(Qt::transparent);
                auto painter = QPainter(&image);
                renderer.paint(painter, QRectF(8, 8, 56, 56),
                    { float(frame) * 2.1f, 20, .5f });
                painter.end();
                auto visible = 0;
                for (auto y = 0; y != image.height(); ++y) {
                    for (auto x = 0; x != image.width(); ++x) {
                        if (qAlpha(image.pixel(x, y))) {
                            ++visible;
                            ASSERT_TRUE(QRect(8, 8, 56, 56).contains(x, y))
                                << model << ' ' << outfit << ' ' << frame;
                        }
                    }
                }
                EXPECT_GT(visible, 100) << model << ' ' << outfit << ' ' << frame;
            }
        }
    }
}

} // namespace
