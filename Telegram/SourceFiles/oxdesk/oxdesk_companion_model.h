#pragma once

#include "oxdesk/oxdesk_companion_rules.h"

#include <QtCore/QRectF>
#include <QtCore/QString>
#include <QtGui/QColor>
#include <QtGui/QVector3D>
#include <array>
#include <vector>

class QPainter;

namespace Extera {

struct CompanionPose {
	float phase;
	float rotation;
	float reaction;
};

class CompanionModel final {
public:
	CompanionModel();
	void setAppearance(CompanionAppearance appearance);
	void paint(
		QPainter &p,
		const QRectF &rect,
		CompanionPose pose) const;

private:
	enum class Part { Body, Head, Eyes, LeftArm, RightArm, Tail, Crown };
	struct Face {
		std::array<QVector3D, 4> points;
		std::array<QVector3D, 4> normals;
		QColor color;
		Part part = Part::Body;
	};

	struct EllipsoidShape {
		QVector3D center;
		QVector3D radius;
		float tilt = 0;
		float taper = 0;
	};
	void ellipsoid(EllipsoidShape shape, QColor color, Part part);
	void cone(
		QVector3D bottom,
		QVector3D top,
		float bottomRadius,
		float topRadius,
		QColor color,
		Part part);

	CompanionAppearance _appearance;
	std::vector<Face> _faces;
};

[[nodiscard]] QColor CompanionPaletteColor(int index);

} // namespace Extera
