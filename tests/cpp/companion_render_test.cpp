#include "oxdesk/oxdesk_companion_model.h"

#include <QtGui/QImage>
#include <QtGui/QPainter>
#include <gtest/gtest.h>

#include <thread>
#include <vector>

using namespace Extera;

namespace {

QImage Render(CompanionAppearance appearance, CompanionPose pose) {
    auto image = QImage(96, 96, QImage::Format_ARGB32_Premultiplied);
    image.fill(Qt::transparent);
    auto model = CompanionModel();
    model.setAppearance(appearance);
    auto painter = QPainter(&image);
    model.paint(painter, QRectF(16, 16, 64, 64), pose);
    painter.end();
    return image;
}

int VisiblePixels(const QImage &image, const QRect &area) {
    auto result = 0;
    for (auto y = area.top(); y <= area.bottom(); ++y) {
        for (auto x = area.left(); x <= area.right(); ++x) {
            result += qAlpha(image.pixel(x, y)) != 0;
        }
    }
    return result;
}

class CompanionRender : public ::testing::TestWithParam<int> {};

TEST_P(CompanionRender, DrawsEachModelWithinBoundsAndRespondsToPose) {
    auto appearance = CompanionAppearance();
    appearance.model = GetParam();
    const auto still = Render(appearance, { -1, 0, 0 });
    const auto moving = Render(appearance, { 4.2f, 35, .7f });
    EXPECT_GT(VisiblePixels(still, QRect(16, 16, 64, 64)), 100);
    EXPECT_EQ(VisiblePixels(still, QRect(0, 0, 96, 16)), 0);
    EXPECT_EQ(VisiblePixels(still, QRect(0, 80, 96, 16)), 0);
    EXPECT_NE(still, moving);
    EXPECT_EQ(still, Render(appearance, { -1, 0, 0 }));
}

INSTANTIATE_TEST_SUITE_P(AllModels, CompanionRender,
    ::testing::Range(0, kCompanionModelCount));

TEST(CompanionRender, PaletteChangesAndIndependentImages) {
    auto appearance = CompanionAppearance();
    const auto original = Render(appearance, { -1, 0, 0 });
    appearance.palette = 4;
    EXPECT_NE(original, Render(appearance, { -1, 0, 0 }));
    auto images = std::vector<QImage>(4);
    auto workers = std::vector<std::thread>();
    for (auto i = 0; i != 4; ++i) {
        workers.emplace_back([&, i] {
            auto local = CompanionAppearance();
            local.palette = 4;
            images[i] = Render(local, { -1, 0, 0 });
        });
    }
    for (auto &worker : workers) {
        worker.join();
    }
    for (const auto &image : images) {
        EXPECT_EQ(image, images.front());
    }
}

} // namespace
