#pragma once

#include "base/basic_types.h"
#include "oxdesk/oxdesk_config.h"
#include "oxdesk/oxdesk_see_through_paint.h"
#include "ui/style/style_core.h"
#include "ui/image/image_prepare.h"
#include "ui/painter.h"

#include <QtCore/QScopedValueRollback>
#include <QtGui/QImage>
#include <QtGui/QPainter>
#include <QtGui/QPainterPath>
#include <QtWidgets/QWidget>

#include <algorithm>

namespace Extera {

// MD3 "Glow and Translucency": the chat bars (header, pinned / bot bars,
// composer) float over the chat and the messages scrolled under them show
// through, blurred, as in the mobile exteraGram.
[[nodiscard]] inline bool SeeThroughBars() {
	return Bool(u"material_design"_q)
		&& Bool(u"ox_md3_chats"_q, true)
		&& Bool(u"ox_md3_glow"_q, true)
		&& Bool(u"md3_glass_headers"_q, true);
}

inline constexpr auto kSeeThroughDownsample = 4;

inline void UpdateSeeThroughBandsForItem(
		not_null<QWidget*> widget,
		QRect viewport,
		int scrollTop,
		int itemTop,
		int itemHeight) {
	if (itemTop < 0 || itemHeight <= 0) {
		return;
	}
	const auto item = QRect(
		0,
		itemTop - scrollTop + viewport.y(),
		widget->width(),
		itemHeight);
	const auto top = QRect(0, 0, widget->width(), viewport.y());
	const auto bottom = QRect(
		0,
		viewport.y() + viewport.height(),
		widget->width(),
		widget->height() - viewport.y() - viewport.height());
	if (Bool(u"md3_glass_headers"_q, true)) {
		widget->update(item.intersected(top));
	}
	widget->update(item.intersected(bottom));
}

// Paints the `source` part of `list` (in its own coordinates) blurred into
// `target` of the painter's device. The list is rendered into an image, not
// through the active painter, so it is safe inside a paintEvent.
inline void PaintSeeThroughBand(
		QPainter &p,
		not_null<QWidget*> list,
		QRect target,
		QRect source,
		bool strongerAtBottom,
		QRect band) {
	if (target.isEmpty() || source.isEmpty()) {
		return;
	}
	const auto percent = std::clamp(
		HasKey(u"ox_md3_glow_blur_percent"_q)
			? Int(u"ox_md3_glow_blur_percent"_q)
			: 35,
		0,
		100);
	const auto rendering = QScopedValueRollback<bool>(RenderingSeeThroughBand, true);
	if (percent == 0) {
		const auto visible = source.intersected(list->rect());
		if (visible.isEmpty()) {
			return;
		}
		auto image = QImage(
			target.size(),
			QImage::Format_ARGB32_Premultiplied);
		if (image.isNull()) {
			return;
		}
		image.fill(Qt::transparent);
		{
			auto q = QPainter(&image);
			if (!q.isActive()) {
				return;
			}
			list->render(
				&q,
				visible.topLeft() - source.topLeft(),
				QRegion(visible),
				QWidget::DrawChildren);
		}
		p.drawImage(target, image);
		return;
	}
	constexpr auto kDown = 2;
	const auto small = QSize(
		std::max((target.width() + kDown - 1) / kDown, 1),
		std::max((target.height() + kDown - 1) / kDown, 1));
	const auto radius = double(style::ConvertScale(24)) * percent
		/ (100 * kDown);
	const auto lowerRadius = int(radius);
	const auto fraction = radius - lowerRadius;
	const auto blurRadius = lowerRadius + (fraction > 0. ? 1 : 0);
	const auto pad = blurRadius * 2 + 2;
	const auto logicalPad = pad * kDown;
	const auto expanded = source.adjusted(
		-logicalPad, -logicalPad, logicalPad, logicalPad);
	const auto visible = expanded.intersected(list->rect());
	if (visible.isEmpty()) {
		return;
	}
	auto image = QImage(
		small + QSize(2 * pad, 2 * pad),
		QImage::Format_ARGB32_Premultiplied);
	if (image.isNull()) {
		return;
	}
	image.fill(Qt::transparent);
	{
		auto q = QPainter(&image);
		if (!q.isActive()) {
			return;
		}
		q.scale(1. / kDown, 1. / kDown);
		list->render(
			&q,
			visible.topLeft() - expanded.topLeft(),
			QRegion(visible),
			QWidget::DrawChildren);
	}
	const auto crop = QRect(QPoint(pad, pad), small);
	const auto sharp = image.copy(crop);
	if (sharp.isNull()) {
		return;
	}
	auto blurred = Images::BlurLargeImage(QImage(image), blurRadius);
	auto lower = (fraction > 0.)
		? Images::BlurLargeImage(std::move(image), lowerRadius).copy(crop)
		: QImage();
	auto original = sharp;
	blurred = blurred.copy(crop);
	if (blurred.isNull()) {
		return;
	}
	// Gradually blend the blur out as the band gets farther from its bar.
	// This also softens the rectangular edge where the rendered band ends.
	const auto height = original.height();
	for (auto y = 0; y != height; ++y) {
		const auto position = std::clamp(
			double(target.y() - band.y() + y * kDown)
					/ std::max(band.height() - 1, 1),
			0.,
			1.);
		const auto progress = strongerAtBottom ? position : 1. - position;
		const auto strength = (percent / 100.) * progress;
		const auto sharp = reinterpret_cast<const QRgb*>(original.constScanLine(y));
		const auto low = lower.isNull()
			? nullptr
			: reinterpret_cast<const QRgb*>(lower.constScanLine(y));
		auto result = reinterpret_cast<QRgb*>(blurred.scanLine(y));
		for (auto x = 0; x != original.width(); ++x) {
			const auto a = sharp[x];
			const auto b = result[x];
			const auto c = low ? low[x] : b;
			const auto mix = [&](int source, int smaller, int larger) {
				return qRound(source * (1. - strength)
					+ (smaller * (1. - fraction) + larger * fraction)
						* strength);
			};
			result[x] = qRgba(
				mix(qRed(a), qRed(c), qRed(b)),
				mix(qGreen(a), qGreen(c), qGreen(b)),
				mix(qBlue(a), qBlue(c), qBlue(b)),
				mix(qAlpha(a), qAlpha(c), qAlpha(b)));
		}
	}
	auto hq = PainterHighQualityEnabler(p);
	p.save();
	p.setRenderHint(QPainter::SmoothPixmapTransform);
	p.drawImage(QRect(target.topLeft(), target.size()), blurred);
	p.restore();
}

// Paints the parts of `list` scrolled above and below `viewport` (the scroll
// area geometry in the painter's coordinates) into the bands around it.
inline void PaintSeeThroughBands(
		QPainter &p,
		not_null<QWidget*> list,
		QRect viewport,
		int scrollTop,
		int width,
		int height,
		QRect clip,
		QRectF headerSurface,
		QRectF composerSurface) {
	p.save();
	p.setClipRect(clip, Qt::IntersectClip);
	const auto band = [&](QRect target, QRectF surface, bool strongerAtBottom) {
		if (surface.isEmpty()) {
			return;
		}
		p.save();
		auto shape = QPainterPath();
		const auto radius = std::min(surface.height() / 2., double(style::ConvertScale(strongerAtBottom ? 22 : 28)));
		shape.addRoundedRect(surface, radius, radius);
		p.setClipPath(shape, Qt::IntersectClip);
		if (!target.intersects(clip) || !surface.intersects(QRectF(clip))) {
			p.restore();
			return;
		}
		auto visible = target;
		const auto clipped = target.intersected(clip);
		const auto first = (clipped.top() - target.top()) / kSeeThroughDownsample;
		const auto last = (clipped.bottom() - target.top()) / kSeeThroughDownsample;
		visible.setTop(target.top() + first * kSeeThroughDownsample);
		visible.setBottom(std::min(
			target.bottom(),
			target.top() + (last + 1) * kSeeThroughDownsample - 1));
		PaintSeeThroughBand(
			p,
			list,
			visible,
			visible.translated(-viewport.x(), scrollTop - viewport.y()),
			strongerAtBottom,
			target);
		p.restore();
	};
	if (Bool(u"md3_glass_headers"_q, true)) {
		band(QRect(0, 0, width, viewport.y()), headerSurface, true);
	}
	band(QRect(
		0,
		viewport.y() + viewport.height(),
		width,
		height - viewport.y() - viewport.height()), composerSurface, false);
	p.restore();
}

} // namespace Extera
