#pragma once

#include <QtCore/QRectF>
#include <QtCore/QString>
#include <QtGui/QColor>
#include <QtGui/QVector3D>
#include <array>
#include <vector>

class QPainter;

namespace Extera {

enum class BadgeKind;

inline constexpr auto kCompanionModelCount = 15;
inline constexpr auto kCompanionOutfitCount = 8;
inline constexpr auto kCompanionPaletteCount = 9;

struct CompanionAppearance {
	int model = 0;
	int outfit = 1;
	int palette = 0;
	int customColor = -1;
	bool motion = true;
	int size = 1;
};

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

struct CompanionLimits {
	int models = 0;
	int outfits = 0;
	int palettes = 0;
	bool customColor = false;
};

[[nodiscard]] QColor CompanionPaletteColor(int index);
[[nodiscard]] CompanionAppearance CompanionForBadge(BadgeKind kind);
[[nodiscard]] CompanionLimits CompanionLimitsForBadge(BadgeKind kind);
[[nodiscard]] QString CompanionRole(BadgeKind kind);
[[nodiscard]] bool CompanionAllowed(BadgeKind kind, CompanionAppearance value);

} // namespace Extera
