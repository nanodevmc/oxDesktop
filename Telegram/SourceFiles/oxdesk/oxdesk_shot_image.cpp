#include "oxdesk/oxdesk_shot_image.h"

#include <algorithm>
#include <cmath>

namespace Extera {

QImage CropTransparentBounds(const QImage &image, double ratio) {
	if (image.isNull() || !std::isfinite(ratio) || ratio <= 0.) {
		return {};
	}
	const auto source = image.convertToFormat(QImage::Format_ARGB32_Premultiplied);
	auto minX = source.width();
	auto minY = source.height();
	auto maxX = -1;
	auto maxY = -1;
	for (auto y = 0; y != source.height(); ++y) {
		const auto line = source.constScanLine(y);
		for (auto x = 0; x != source.width(); ++x) {
			if (qAlpha(reinterpret_cast<const QRgb*>(line)[x])) {
				minX = std::min(minX, x);
				minY = std::min(minY, y);
				maxX = std::max(maxX, x);
				maxY = std::max(maxY, y);
			}
		}
	}
	if (maxX < minX || maxY < minY) {
		return {};
	}
	const auto pad = int(std::lround(std::min(
		4. * ratio, double(std::max(source.width(), source.height())))));
	const auto left = minX - std::min(pad, minX);
	const auto top = minY - std::min(pad, minY);
	const auto right = maxX + std::min(pad, source.width() - 1 - maxX);
	const auto bottom = maxY + std::min(pad, source.height() - 1 - maxY);
	auto result = source.copy(left, top, right - left + 1, bottom - top + 1);
	result.setDevicePixelRatio(ratio);
	return result;
}

} // namespace Extera
