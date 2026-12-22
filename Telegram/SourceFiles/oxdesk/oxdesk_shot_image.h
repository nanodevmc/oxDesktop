#pragma once

#include <QtGui/QImage>

namespace Extera {

[[nodiscard]] QImage CropTransparentBounds(const QImage &image, double ratio);

} // namespace Extera
