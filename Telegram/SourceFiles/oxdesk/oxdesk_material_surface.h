#pragma once

#include "oxdesk/oxdesk_config.h"
#include "ui/widgets/checkbox.h"

#include <QtGui/QLinearGradient>
#include <QtGui/QPainter>

#include <algorithm>

namespace Extera {

[[nodiscard]] inline bool MaterialHeaders() {
	return Ui::MaterialDesign()
		&& Bool(u"ox_md3_glow"_q, true)
		&& Bool(u"md3_glass_headers"_q, true);
}

[[nodiscard]] inline bool MaterialMedia() {
	return Ui::MaterialDesign() && Ui::MaterialMenus()
		&& Bool(u"ox_md3_glow"_q, true)
		&& Bool(u"md3_glass_media"_q, true);
}

[[nodiscard]] inline bool MaterialPlayer() {
	return Ui::MaterialDesign() && Ui::MaterialMenus()
		&& Bool(u"ox_md3_glow"_q, true)
		&& Bool(u"md3_glass_player"_q, true);
}

inline void PaintMaterialWash(
		QPainter &p,
		QRectF rect,
		double radius,
		QColor tint) {
	if (rect.isEmpty()) {
		return;
	}
	const auto strength = std::clamp(Int(u"ox_md3_glow_blur_percent"_q), 0, 100);
	tint.setAlpha(8 + strength * 18 / 100);
	auto gradient = QLinearGradient(rect.topLeft(), rect.bottomLeft());
	gradient.setColorAt(0., tint);
	tint.setAlpha(0);
	gradient.setColorAt(1., tint);
	p.save();
	p.setRenderHint(QPainter::Antialiasing);
	p.setPen(Qt::NoPen);
	p.setBrush(gradient);
	p.drawRoundedRect(rect, radius, radius);
	p.restore();
}

}
