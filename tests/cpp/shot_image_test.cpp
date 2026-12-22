#include "oxdesk/oxdesk_shot_image.h"

#include <gtest/gtest.h>

#include <limits>

using namespace Extera;

TEST(ShotImage, CropsTransparentMarginsAndPreservesPixelRatio) {
    auto image = QImage(40, 30, QImage::Format_ARGB32_Premultiplied);
    image.fill(Qt::transparent);
    image.setPixelColor(15, 10, QColor(100, 50, 20, 128));
    image.setPixelColor(22, 17, QColor(10, 20, 30, 255));
    const auto cropped = CropTransparentBounds(image, 2.);
    ASSERT_EQ(cropped.size(), QSize(24, 24));
    EXPECT_DOUBLE_EQ(cropped.devicePixelRatio(), 2.);
    EXPECT_EQ(cropped.pixelColor(8, 8), image.pixelColor(15, 10));
    EXPECT_EQ(cropped.pixelColor(15, 15), image.pixelColor(22, 17));
    EXPECT_EQ(cropped.pixelColor(0, 0).alpha(), 0);
}

TEST(ShotImage, HandlesEmptyOpaqueAndDifferentFormats) {
    EXPECT_TRUE(CropTransparentBounds({}, 1.).isNull());
    auto transparent = QImage(8, 8, QImage::Format_ARGB32);
    transparent.fill(Qt::transparent);
    EXPECT_TRUE(CropTransparentBounds(transparent, 1.).isNull());
    auto opaque = QImage(8, 5, QImage::Format_RGB888);
    opaque.fill(QColor(20, 80, 120));
    const auto result = CropTransparentBounds(opaque, 1.);
    ASSERT_EQ(result.size(), opaque.size());
    EXPECT_EQ(result.pixelColor(0, 0), opaque.pixelColor(0, 0));
}

TEST(ShotImage, RejectsInvalidRatiosAndClampsLargePadding) {
    auto image = QImage(12, 12, QImage::Format_ARGB32);
    image.fill(Qt::transparent);
    image.setPixelColor(0, 0, Qt::red);
    for (const auto ratio : { 0., -1., std::numeric_limits<double>::infinity(),
            std::numeric_limits<double>::quiet_NaN() }) {
        EXPECT_TRUE(CropTransparentBounds(image, ratio).isNull());
    }
    EXPECT_EQ(CropTransparentBounds(image, 1000000.).size(), image.size());
}
