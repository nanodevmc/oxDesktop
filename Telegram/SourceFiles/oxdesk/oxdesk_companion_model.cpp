#include "oxdesk/oxdesk_companion_model.h"

#include "oxdesk/oxdesk_badges.h"

#include <QtGui/QMatrix4x4>
#include <QtGui/QPainter>
#include <QtGui/QImage>
#include <QtGui/QPolygonF>
#include <algorithm>
#include <cmath>
#include <limits>

namespace Extera {
namespace {

constexpr auto kPi = 3.14159265f;
constexpr auto kSegments = 24;
constexpr auto kRings = 16;

struct Shape {
	float width;
	float height;
	float depth;
	float taper;
	float headTaper;
};

constexpr Shape kShapes[] = {
	{ .40f, .52f, .32f, -.22f, -.18f },
	{ .37f, .53f, .31f, -.20f, -.12f },
	{ .42f, .54f, .34f, -.18f, .10f },
	{ .49f, .50f, .39f, -.08f, .12f },
	{ .48f, .49f, .38f, -.08f, .20f },
	{ .39f, .55f, .31f, -.22f, -.20f },
	{ .42f, .52f, .34f, -.16f, .04f },
	{ .43f, .51f, .34f, -.16f, -.10f },
	{ .36f, .57f, .32f, -.25f, -.12f },
	{ .42f, .49f, .34f, -.12f, .24f },
	{ .40f, .60f, .35f, -.35f, -.12f },
	{ .50f, .43f, .38f, -.18f, -.42f },
	{ .40f, .56f, .32f, -.22f, -.16f },
	{ .38f, .50f, .31f, -.20f, -.12f },
	{ .49f, .49f, .40f, -.06f, .22f },
};
static_assert(std::size(kShapes) == kCompanionModelCount);

struct Species {
	uint32 primary;
	uint32 light;
	uint32 accent;
	float width;
	float height;
};

constexpr Species kSpecies[] = {
	{ 0xe78438, 0xffddaa, 0x633d30, 0.53f, 0.51f },
	{ 0x8596ac, 0xebe0cb, 0x44495c, 0.51f, 0.49f },
	{ 0xd9a5c1, 0xffdfdf, 0x8c597e, 0.49f, 0.50f },
	{ 0xa66c46, 0xf2cda2, 0x62402f, 0.57f, 0.54f },
	{ 0xeee9e0, 0xfff9ed, 0x3e4351, 0.55f, 0.52f },
	{ 0x75889e, 0xd8dce2, 0x465269, 0.55f, 0.53f },
	{ 0xb77b4f, 0xffdaae, 0x724737, 0.53f, 0.50f },
	{ 0x938271, 0xded3ba, 0x493f3b, 0.54f, 0.51f },
	{ 0x9e704d, 0xf2d5a5, 0x654331, 0.51f, 0.49f },
	{ 0x8b83ae, 0xf5dfbf, 0x53476e, 0.56f, 0.54f },
	{ 0x587ca3, 0xe7f3fa, 0xe19a39, 0.52f, 0.53f },
	{ 0x6da84e, 0xd9e9a1, 0x477441, 0.55f, 0.48f },
	{ 0x569b84, 0xc3e6ae, 0x437367, 0.55f, 0.53f },
	{ 0xe7a1bb, 0xffd9dc, 0xad5f88, 0.53f, 0.51f },
	{ 0xad805c, 0xe8c49b, 0x745342, 0.59f, 0.49f },
};
static_assert(std::size(kSpecies) == kCompanionModelCount);

constexpr uint32 kPalettes[] = {
	0x5189dc, 0xe86545, 0x48ae8c, 0x3e8ecb, 0x9272d3,
	0xdf6e9a, 0x518d57, 0x596887, 0xe5ac43,
};
static_assert(std::size(kPalettes) == kCompanionPaletteCount);

QColor Color(uint32 rgb) {
	return QColor::fromRgb(rgb);
}

QColor Blend(QColor a, QColor b, float amount) {
	const auto mix = [=](int x, int y) {
		return int(std::round(double(x) + double(y - x) * amount));
	};
	return QColor(mix(a.red(), b.red()), mix(a.green(), b.green()),
		mix(a.blue(), b.blue()));
}

struct Vertex {
	float x = 0;
	float y = 0;
	float depth = 0;
	float light = 0;
};

void Rasterize(
		QImage &image,
		std::vector<float> &depth,
		const std::array<Vertex, 3> &v,
		QColor color) {
	const auto &a = v[0];
	const auto &b = v[1];
	const auto &c = v[2];
	const auto area = (b.y - c.y) * (a.x - c.x)
		+ (c.x - b.x) * (a.y - c.y);
	if (std::abs(area) < .00001f) {
		return;
	}
	const auto left = std::max(0, int(std::floor(std::min({a.x, b.x, c.x}))));
	const auto right = std::min(image.width() - 1,
		int(std::ceil(std::max({a.x, b.x, c.x}))));
	const auto top = std::max(0, int(std::floor(std::min({a.y, b.y, c.y}))));
	const auto bottom = std::min(image.height() - 1,
		int(std::ceil(std::max({a.y, b.y, c.y}))));
	const auto inverse = 1.f / area;
	for (auto y = top; y <= bottom; ++y) {
		auto row = reinterpret_cast<QRgb*>(image.scanLine(y));
		for (auto x = left; x <= right; ++x) {
			const auto dx = float(x) + .5f - c.x;
			const auto dy = float(y) + .5f - c.y;
			const auto u = ((b.y - c.y) * dx + (c.x - b.x) * dy) * inverse;
			const auto w = ((c.y - a.y) * dx + (a.x - c.x) * dy) * inverse;
			const auto t = 1.f - u - w;
			if (u < 0 || w < 0 || t < 0) {
				continue;
			}
			const auto z = u * a.depth + w * b.depth + t * c.depth;
			const auto index = y * image.width() + x;
			if (z <= depth[index]) {
				continue;
			}
			depth[index] = z;
			const auto light = u * a.light + w * b.light + t * c.light;
			const auto channel = [=](int value) {
				return std::clamp(int(float(value) * light), 0, 255);
			};
			row[x] = qRgb(channel(color.red()), channel(color.green()),
				channel(color.blue()));
		}
	}
}

} // namespace

QColor CompanionPaletteColor(int index) {
	return Color(kPalettes[std::clamp(index, 0, kCompanionPaletteCount - 1)]);
}

CompanionModel::CompanionModel() = default;

void CompanionModel::ellipsoid(
		EllipsoidShape shape,
		QColor color,
		Part part) {
	const auto center = shape.center;
	const auto radius = shape.radius;
	const auto taper = shape.taper;
	const auto angle = shape.tilt * kPi / 180.f;
	const auto c = std::cos(angle);
	const auto s = std::sin(angle);
	const auto segments = std::clamp(
		int(std::max({ radius.x(), radius.y(), radius.z() }) * 48),
		8,
		kSegments);
	const auto rings = std::max(6, segments * kRings / kSegments);
	const auto point = [=](int ring, int segment) {
		const auto t = -kPi / 2 + kPi * float(ring) / float(rings);
		const auto a = 2 * kPi * float(segment) / float(segments);
		const auto scale = 1.f + taper * std::sin(t);
		const auto x = radius.x() * std::cos(t) * std::cos(a) * scale;
		const auto y = radius.y() * std::sin(t);
		const auto z = radius.z() * std::cos(t) * std::sin(a) * scale;
		return center + QVector3D(x * c - y * s, x * s + y * c, z);
	};
	const auto normal = [=](int ring, int segment) {
		const auto t = -kPi / 2 + kPi * float(ring) / float(rings);
		const auto a = 2 * kPi * float(segment) / float(segments);
		const auto scale = 1.f + taper * std::sin(t);
		const auto x = std::cos(t) * std::cos(a) / radius.x();
		const auto z = std::cos(t) * std::sin(a) / radius.z();
		const auto y = (std::sin(t) - taper * (
			radius.x() * std::cos(t) * std::cos(a) * x
			+ radius.z() * std::cos(t) * std::sin(a) * z)) / radius.y();
		return QVector3D(
			x / scale * c - y * s,
			x / scale * s + y * c,
			z / scale).normalized();
	};
	for (auto r = 0; r != rings; ++r) {
		for (auto i = 0; i != segments; ++i) {
			_faces.push_back({{
				point(r, i), point(r + 1, i),
				point(r + 1, i + 1), point(r, i + 1),
			}, {
				normal(r, i), normal(r + 1, i),
				normal(r + 1, i + 1), normal(r, i + 1),
			}, color, part});
		}
	}
}

void CompanionModel::cone(
		QVector3D bottom,
		QVector3D top,
		float bottomRadius,
		float topRadius,
		QColor color,
		Part part) {
	const auto axis = (top - bottom).normalized();
	const auto side = QVector3D::crossProduct(
		axis,
		std::abs(axis.y()) < .9f ? QVector3D(0, 1, 0) : QVector3D(1, 0, 0)
	).normalized();
	const auto other = QVector3D::crossProduct(axis, side);
	const auto point = [=](int i, QVector3D center, float radius) {
		const auto a = 2 * kPi * float(i) / float(kSegments);
		return center + radius * (side * std::cos(a) + other * std::sin(a));
	};
	const auto normal = [=](int i) {
		const auto a = 2 * kPi * float(i) / float(kSegments);
		const auto radial = side * std::cos(a) + other * std::sin(a);
		return (radial * (top - bottom).length()
			+ axis * (bottomRadius - topRadius)).normalized();
	};
	for (auto i = 0; i != kSegments; ++i) {
		_faces.push_back({{
			point(i, bottom, bottomRadius),
			point(i + 1, bottom, bottomRadius),
			point(i + 1, top, topRadius),
			point(i, top, topRadius),
		}, {
			normal(i), normal(i + 1), normal(i + 1), normal(i),
		}, color, part});
	}
}

void CompanionModel::setAppearance(CompanionAppearance appearance) {
	appearance.model = std::clamp(appearance.model, 0, kCompanionModelCount - 1);
	appearance.outfit = std::clamp(appearance.outfit, 0, kCompanionOutfitCount - 1);
	appearance.palette = std::clamp(appearance.palette, 0, kCompanionPaletteCount - 1);
	_appearance = appearance;
	_faces.clear();
	_faces.reserve(6000);
	const auto &spec = kSpecies[appearance.model];
	const auto custom = appearance.customColor >= 0 && appearance.customColor <= 0xffffff;
	const auto fabric = custom ? Color(appearance.customColor) : Color(kPalettes[appearance.palette]);
	const auto primary = Blend(Color(spec.primary), fabric, custom ? .92f : .68f);
	const auto light = Blend(Color(spec.light), fabric, custom ? .65f : .35f);
	const auto accent = Blend(Color(spec.accent), fabric, custom ? .55f : .4f);
	const auto trim = Blend(fabric, QColor(255, 230, 177), .55f);
	const auto dark = QColor(42, 37, 46);
	const auto pink = QColor(222, 130, 142);
	const auto body = Part::Body;
	const auto head = Part::Head;
	const auto eyes = Part::Eyes;
	const auto tail = Part::Tail;
	const auto model = appearance.model;

	const auto &shape = kShapes[model];
	ellipsoid(
		{ {0, -.38f, 0}, {shape.width, shape.height, shape.depth}, 0, shape.taper },
		primary,
		body);
	if (model == 9) {
		for (const auto sign : { -1.f, 1.f }) {
			ellipsoid(
				{ {sign * .19f, -.40f, .24f}, {.17f, .34f, .13f}, sign * 12, -.18f },
				light,
				body);
		}
	} else {
		ellipsoid({ {0, -.39f, .25f}, {.29f, .37f, .14f}, 0, shape.taper }, light, body);
	}
	for (const auto sign : { -1.f, 1.f }) {
		const auto arm = (sign < 0) ? Part::LeftArm : Part::RightArm;
		ellipsoid(
			{ {sign * .44f, -.34f, .02f}, {.16f, .36f, .18f}, sign * 24 },
			(model == 10) ? accent : primary,
			arm);
		ellipsoid({ {sign * .44f, -.61f, .08f}, {.15f, .15f, .16f} }, primary, arm);
		ellipsoid(
			{ {sign * .24f, -.91f, .13f}, {.19f, .15f, .27f} },
			(model == 10) ? spec.accent == 0 ? primary : Color(spec.accent) : accent,
			body);
	}

	if (model == 0 || model == 1 || model == 5 || model == 6) {
		ellipsoid({ {.48f, -.55f, -.24f}, {.23f, .39f, .21f}, -42 }, primary, tail);
		ellipsoid({ {.72f, -.35f, -.24f}, {.22f, .31f, .20f}, -35 }, light, tail);
	} else if (model == 7 || model == 8 || model == 12) {
		ellipsoid({ {.48f, -.61f, -.28f}, {.23f, .37f, .20f}, -50 }, accent, tail);
		ellipsoid({ {.73f, -.49f, -.28f}, {.17f, .30f, .17f}, -62 }, primary, tail);
	}

	ellipsoid(
		{ {0, .35f, .02f}, {spec.width, spec.height, .40f}, 0, shape.headTaper },
		primary,
		head);
	if (model == 0 || model == 1 || model == 5 || model == 6) {
		for (const auto sign : { -1.f, 1.f }) {
			if (model == 6) {
				ellipsoid({ {sign * .48f, .29f, -.01f}, {.18f, .34f, .17f}, sign * 12 }, accent, head);
			} else {
				cone({sign * .30f, .67f, .01f}, {sign * .43f, 1.07f, .02f},
					.20f, .015f, primary, head);
				cone({sign * .32f, .70f, .12f}, {sign * .42f, .99f, .12f},
					.11f, .005f, pink, head);
			}
		}
	} else if (model == 2) {
		for (const auto sign : { -1.f, 1.f }) {
			ellipsoid({ {sign * .23f, .95f, .01f}, {.15f, .44f, .15f}, sign * -12 }, primary, head);
			ellipsoid({ {sign * .23f, .97f, .13f}, {.09f, .32f, .07f}, sign * -12 }, pink, head);
		}
	} else if (model == 3 || model == 4 || model == 7 || model == 8) {
		for (const auto sign : { -1.f, 1.f }) {
			ellipsoid(
				{ {sign * .42f, .70f, -.02f}, {.18f, .20f, .16f} },
				(model == 4 || model == 7) ? accent : primary,
				head);
			ellipsoid(
				{ {sign * .42f, .71f, .10f}, {.10f, .12f, .08f} },
				Blend(light, pink, .35f),
				head);
		}
	} else if (model == 9) {
		for (const auto sign : { -1.f, 1.f }) {
			cone({sign * .31f, .69f, -.02f}, {sign * .43f, .97f, -.02f},
				.16f, .01f, accent, head);
		}
	} else if (model == 11) {
		for (const auto sign : { -1.f, 1.f }) {
			ellipsoid({ {sign * .27f, .71f, .06f}, {.23f, .23f, .21f} }, primary, head);
		}
	} else if (model == 12) {
		for (const auto sign : { -1.f, 1.f }) {
			cone({sign * .31f, .69f, 0}, {sign * .43f, 1.02f, -.03f},
				.14f, .01f, trim, head);
		}
		for (auto i = -1; i <= 1; ++i) {
			cone({float(i) * .17f, .77f, -.15f}, {float(i) * .17f, .96f, -.15f},
				.10f, .01f, accent, head);
		}
	} else if (model == 13) {
		for (const auto sign : { -1.f, 1.f }) {
			for (auto i = 0; i != 3; ++i) {
				const auto y = .18f + float(i) * .21f;
				cone({sign * .40f, y, 0}, {sign * (.74f + float(i) * .035f), y + .12f, 0},
					.11f, .025f, accent, head);
				ellipsoid(
					{ {sign * (.72f + float(i) * .035f), y + .12f, 0}, {.09f, .10f, .09f} },
					pink,
					head);
			}
		}
	}

	if (model == 4 || model == 7) {
		for (const auto sign : { -1.f, 1.f }) {
			ellipsoid({ {sign * .23f, .40f, .32f}, {.24f, .21f, .12f}, sign * -15 }, accent, head);
		}
	}
	if (model == 9) {
		for (const auto sign : { -1.f, 1.f }) {
			ellipsoid({ {sign * .24f, .41f, .32f}, {.28f, .30f, .13f} }, light, head);
		}
	}
	if (model == 9 || model == 10) {
		cone({0, .27f, .37f}, {0, .14f, .54f}, .13f, .015f,
			Color(0xe4a241), head);
	} else {
		ellipsoid({ {0, .15f, .34f}, {model == 14 ? .35f : .28f, .20f, .17f} }, light, head);
		ellipsoid({ {0, .24f, .49f}, {.105f, .073f, .075f} }, dark, head);
	}
	for (const auto sign : { -1.f, 1.f }) {
		const auto x = sign * .22f;
		const auto y = (model == 11) ? .65f : .43f;
		ellipsoid({ {x, y, .43f}, {.095f, .13f, .072f} }, dark, eyes);
		ellipsoid(
			{ {x - .025f, y + .047f, .488f}, {.028f, .032f, .025f} },
			QColor(255, 251, 233),
			eyes);
		if (model != 9 && model != 10) {
			ellipsoid(
				{ {sign * .35f, .24f, .37f}, {.10f, .046f, .04f} },
				Blend(primary, pink, .7f),
				head);
		}
	}

	if (model == 0) {
		for (const auto sign : { -1.f, 1.f }) {
			ellipsoid({ {sign * .34f, .20f, .33f}, {.19f, .11f, .12f}, sign * -22 }, light, head);
		}
	} else if (model == 1 || model == 8) {
		for (const auto sign : { -1.f, 1.f }) {
			for (auto i = -1; i <= 1; ++i) {
				ellipsoid(
					{ {sign * .36f, .19f + float(i) * .06f, .43f}, {.21f, .012f, .025f}, sign * float(i * 15) },
					accent,
					head);
			}
		}
	} else if (model == 5) {
		for (const auto sign : { -1.f, 1.f }) {
			cone({sign * .40f, .26f, .06f}, {sign * .68f, .13f, .06f},
				.17f, .01f, light, head);
		}
	} else if (model == 6) {
		ellipsoid({ {-.28f, .56f, .30f}, {.17f, .21f, .09f}, -20 }, accent, head);
	} else if (model == 7) {
		for (auto i = 0; i != 3; ++i) {
			ellipsoid(
				{ {.48f + float(i) * .09f, -.57f + float(i) * .035f, -.16f}, {.14f, .07f, .11f}, -42 },
				accent,
				tail);
		}
	} else if (model == 9) {
		for (const auto sign : { -1.f, 1.f }) {
			for (auto i = 0; i != 3; ++i) {
				ellipsoid(
					{ {sign * .18f, -.26f - float(i) * .15f, .37f}, {.07f, .035f, .04f}, sign * 18 },
					accent,
					body);
			}
		}
	} else if (model == 12) {
		for (const auto sign : { -1.f, 1.f }) {
			ellipsoid({ {sign * .57f, -.28f, -.27f}, {.17f, .44f, .11f}, sign * -38 }, accent, tail);
			ellipsoid({ {sign * .66f, -.25f, -.26f}, {.11f, .30f, .09f}, sign * -38 }, light, tail);
		}
	} else if (model == 14) {
		for (const auto sign : { -1.f, 1.f }) {
			ellipsoid({ {sign * .37f, .72f, -.02f}, {.13f, .15f, .12f} }, primary, head);
		}
	}

	if (model == 0 || model == 1 || model == 5) {
		for (const auto sign : { -1.f, 1.f }) {
			const auto count = (model == 5) ? 3 : 2;
			for (auto i = 0; i != count; ++i) {
				const auto y = .30f - float(i) * .10f;
				cone({sign * .39f, y, .12f},
					{sign * (.66f - float(i) * .035f), y - .12f, .13f},
					.11f, .008f, light, head);
			}
		}
	} else if (model == 3 || model == 4 || model == 7) {
		for (const auto sign : { -1.f, 1.f }) {
			ellipsoid({ {sign * .12f, .12f, .45f}, {.12f, .12f, .10f}, sign * 12, -.12f }, light, head);
			ellipsoid({ {sign * .065f, .25f, .55f}, {.025f, .025f, .018f} }, accent, head);
		}
	} else if (model == 8) {
		for (const auto sign : { -1.f, 1.f }) {
			for (auto i = 0; i != 3; ++i) {
				cone({sign * .19f, .16f - float(i) * .045f, .48f},
					{sign * .48f, .20f - float(i) * .10f, .44f},
					.012f, .003f, accent, head);
			}
		}
	} else if (model == 10) {
		for (const auto sign : { -1.f, 1.f }) {
			ellipsoid(
				{ {sign * .51f, -.37f, -.01f}, {.12f, .43f, .20f}, sign * 16, -.35f },
				accent,
				(sign < 0) ? Part::LeftArm : Part::RightArm);
			ellipsoid(
				{ {sign * .24f, -.98f, .20f}, {.20f, .08f, .25f}, sign * 8, .20f },
				Color(0xe4a241),
				body);
		}
	} else if (model == 11) {
		for (const auto sign : { -1.f, 1.f }) {
			ellipsoid(
				{ {sign * .33f, -.68f, .12f}, {.25f, .23f, .25f}, sign * 30, -.15f },
				primary,
				body);
			for (auto i = 0; i != 3; ++i) {
				cone({sign * .23f, -.92f, .25f},
					{sign * (.12f + float(i) * .12f), -1.02f, .36f},
					.045f, .01f, primary, body);
			}
		}
	} else if (model == 13) {
		for (const auto sign : { -1.f, 1.f }) {
			for (auto i = 0; i != 3; ++i) {
				const auto y = .18f + float(i) * .21f;
				for (auto j = 0; j != 2; ++j) {
					cone({sign * .60f, y + .07f, .02f},
						{sign * .76f, y + .04f + float(j) * .13f, .02f},
						.027f, .005f, pink, head);
				}
			}
		}
	} else if (model == 14) {
		ellipsoid({ {0, .18f, .40f}, {.34f, .18f, .19f}, 0, .15f }, light, head);
		for (const auto sign : { -1.f, 1.f }) {
			ellipsoid({ {sign * .13f, .27f, .56f}, {.035f, .026f, .022f} }, accent, head);
		}
	}

	for (const auto sign : { -1.f, 1.f }) {
		const auto arm = (sign < 0) ? Part::LeftArm : Part::RightArm;
		ellipsoid(
			{ {sign * .44f, -.61f, .22f}, {.075f, .085f, .035f} },
			Blend(primary, pink, .65f),
			arm);
		ellipsoid(
			{ {sign * .44f, -.50f, .19f}, {.045f, .045f, .03f} },
			Blend(primary, pink, .65f),
			arm);
		if (model != 11) {
			ellipsoid(
				{ {sign * .22f, .61f, .37f}, {.105f, .025f, .045f}, sign * -12 },
				Blend(primary, accent, .6f),
				head);
		}
		if (model != 9 && model != 10) {
			ellipsoid(
				{ {sign * .065f, .095f, .491f}, {.075f, .018f, .025f}, sign * 18 },
				Blend(dark, pink, .4f),
				head);
		}
	}

	switch (appearance.outfit) {
	case 1:
		ellipsoid({ {0, -.10f, .16f}, {.42f, .13f, .32f} }, fabric, body);
		ellipsoid({ {.22f, -.32f, .39f}, {.13f, .28f, .08f}, 15 }, fabric, body);
		ellipsoid({ {.25f, -.53f, .42f}, {.11f, .04f, .07f} }, trim, body);
		break;
	case 2:
		ellipsoid({ {0, -.42f, .07f}, {.46f, .47f, .35f} }, fabric, body);
		ellipsoid({ {0, -.39f, .41f}, {.14f, .34f, .07f} }, light, body);
		for (auto i = 0; i != 3; ++i) {
			ellipsoid({ {.19f, -.25f - float(i) * .15f, .41f}, {.045f, .045f, .04f} }, trim, body);
		}
		break;
	case 3:
		cone({0, -.88f, -.10f}, {0, -.02f, .04f}, .63f, .27f, fabric, body);
		ellipsoid({ {0, -.42f, .34f}, {.34f, .40f, .10f} }, fabric, body);
		ellipsoid({ {0, -.04f, .30f}, {.20f, .08f, .10f} }, trim, body);
		break;
	case 4:
		ellipsoid({ {0, .83f, .02f}, {.31f, .09f, .27f} }, trim, Part::Crown);
		for (auto i = -1; i <= 1; ++i) {
			cone({float(i) * .18f, .86f, .08f}, {float(i) * .21f, 1.08f, .08f},
				.105f, .01f, trim, Part::Crown);
			ellipsoid({ {float(i) * .18f, .87f, .27f}, {.055f, .06f, .04f} }, fabric, Part::Crown);
		}
		break;
	case 5:
		ellipsoid({ {0, .84f, .02f}, {.43f, .08f, .32f} }, fabric, head);
		cone({0, .86f, .02f}, {-.12f, 1.38f, .02f}, .28f, .015f, fabric, head);
		ellipsoid({ {0, .91f, .04f}, {.26f, .055f, .23f} }, trim, head);
		ellipsoid({ {-.06f, 1.10f, .19f}, {.065f, .085f, .035f} }, trim, head);
		break;
	case 6:
		ellipsoid({ {0, -.06f, .02f}, {.40f, .14f, .32f} }, fabric, body);
		ellipsoid({ {0, .35f, -.20f}, {.60f, .58f, .29f} }, fabric, head);
		for (const auto sign : { -1.f, 1.f }) {
			ellipsoid({ {sign * .53f, .35f, .04f}, {.10f, .18f, .14f} }, trim, head);
		}
		break;
	case 7:
		for (const auto sign : { -1.f, 1.f }) {
			ellipsoid({ {sign * .17f, -.07f, .33f}, {.17f, .12f, .07f}, sign * 18 }, fabric, body);
		}
		ellipsoid({ {0, -.07f, .39f}, {.08f, .09f, .07f} }, trim, body);
		break;
	default:
		break;
	}
}

CompanionAppearance CompanionForBadge(BadgeKind kind) {
	switch (kind) {
	case BadgeKind::Owner: return { 12, 4, 8 };
	case BadgeKind::Developer: return { 5, 6, 4 };
	case BadgeKind::Official: return { 9, 5, 3 };
	case BadgeKind::Extera: return { 0, 1, 3 };
	case BadgeKind::Bughelper: return { 11, 2, 2 };
	case BadgeKind::Donor: return { 2, 3, 4 };
	case BadgeKind::Custom: return { 1, 1, 4 };
	case BadgeKind::Trusted: return { 14, 3, 4 };
	case BadgeKind::None: return { 8, 0, 0 };
	}
	return {};
}

CompanionLimits CompanionLimitsForBadge(BadgeKind kind) {
	switch (kind) {
	case BadgeKind::Owner:
	case BadgeKind::Developer: return { 15, 8, 9, true };
	case BadgeKind::Official: return { 15, 7, 9, true };
	case BadgeKind::Extera: return { 12, 7, 9, true };
	case BadgeKind::Bughelper: return { 12, 5, 6, false };
	case BadgeKind::Donor: return { 5, 4, 5, false };
	case BadgeKind::Custom: return { 5, 3, 4, false };
	case BadgeKind::Trusted: return { 15, 4, 5, false };
	case BadgeKind::None: return {};
	}
	return {};
}

QString CompanionRole(BadgeKind kind) {
	switch (kind) {
	case BadgeKind::Owner: return u"owner"_q;
	case BadgeKind::Developer: return u"developer"_q;
	case BadgeKind::Official: return u"official"_q;
	case BadgeKind::Extera: return u"extera"_q;
	case BadgeKind::Bughelper: return u"bughelper"_q;
	case BadgeKind::Donor: return u"donor"_q;
	case BadgeKind::Custom: return u"custom"_q;
	case BadgeKind::Trusted: return u"trusted"_q;
	case BadgeKind::None: return {};
	}
	return {};
}

bool CompanionAllowed(BadgeKind kind, CompanionAppearance value) {
	const auto limits = CompanionLimitsForBadge(kind);
	return value.model >= 0 && value.model < limits.models
		&& value.outfit >= 0 && value.outfit < limits.outfits
		&& value.palette >= 0 && value.palette < limits.palettes
		&& (value.customColor == -1
			|| (limits.customColor
				&& value.customColor >= 0 && value.customColor <= 0xffffff))
		&& value.size >= 0 && value.size <= 2;
}

void CompanionModel::paint(
		QPainter &p,
		const QRectF &rect,
		CompanionPose pose) const {
	const auto [phase, rotation, reaction] = pose;
	if (rect.isEmpty()) {
		return;
	}
	const auto moving = (phase >= 0);
	const auto sway = moving ? std::sin(phase * (2 * kPi / 3.f)) : 0.f;
	const auto breath = moving ? (1 - std::cos(phase * (2 * kPi / 3.f))) * .012f : 0.f;
	const auto gestureTime = moving ? std::fmod(phase, 18.f) : 0.f;
	const auto gesture = int(gestureTime / 3.f);
	const auto waveTime = std::fmod(gestureTime, 3.f);
	const auto glanceTime = std::clamp((waveTime - .15f) / 1.2f, 0.f, 1.f);
	const auto glance = std::sin(glanceTime * kPi);
	const auto waveProgress = std::clamp((waveTime - 1.5f) / 1.3f, 0.f, 1.f);
	const auto wave = std::pow(std::sin(waveProgress * kPi), 2.f);
	const auto waveHand = (gesture == 0) ? wave : 0.f;
	const auto scratch = (gesture == 1) ? wave : 0.f;
	const auto spin = (gesture == 2) ? waveProgress : 0.f;
	const auto clap = (gesture == 3) ? wave : 0.f;
	const auto salute = (gesture == 4) ? wave : 0.f;
	const auto exercise = (gesture == 5) ? wave : 0.f;
	const auto flaps = (_appearance.model == 9
		|| _appearance.model == 10
		|| _appearance.model == 12);
	const auto hops = (_appearance.model == 2 || _appearance.model == 11);
	const auto blink = moving && waveTime > 1.32f && waveTime < 1.47f;
	auto world = QMatrix4x4();
	world.translate(0, breath + .07f * reaction + (hops ? .07f * wave : 0), 0);
	world.rotate(rotation + sway * 2 + reaction * 8
		+ 360.f * spin * spin * (3.f - 2.f * spin), 0, 1, 0);
	auto head = world;
	head.translate(0, .29f, 0);
	head.rotate(sway * 2 + glance * 4 - reaction * 9, 0, 0, 1);
	head.rotate(glance * 13 + reaction * 5, 0, 1, 0);
	head.translate(0, -.29f, 0);
	auto eyes = head;
	if (blink) {
		eyes.translate(0, .43f, 0);
		eyes.scale(1, .08f, 1);
		eyes.translate(0, -.43f, 0);
	}
	auto left = world;
	left.translate(-.38f, -.11f, 0);
	left.rotate(sway * 4 + reaction * 28 + clap * 55
		- exercise * (65 + 25 * std::sin(waveTime * 9))
		- (flaps ? waveHand * (34 + 9 * std::sin(waveTime * 11)) : 0),
		0, 0, 1);
	left.translate(.38f, .11f, 0);
	auto right = world;
	right.translate(.38f, -.11f, 0);
	right.rotate(
		-sway * 4 + reaction * 70
			+ waveHand * (145 + 12 * std::sin(waveTime * 11))
			+ scratch * (120 + 8 * std::sin(waveTime * 18))
			- clap * (55 + 12 * std::sin(waveTime * 18))
			+ salute * 135
			+ exercise * (65 - 25 * std::sin(waveTime * 9)),
		0, 0, 1);
	right.translate(-.38f, .11f, 0);
	auto tail = world;
	tail.translate(.34f, -.62f, -.22f);
	tail.rotate(sway * 10 + reaction * 15 + wave * 14, 0, 1, 0);
	tail.translate(-.34f, .62f, .22f);
	auto crown = head;
	crown.translate(0, salute * .30f, 0);
	const auto matrices = std::array<QMatrix4x4, 7>{
		world, head, eyes, left, right, tail, crown,
	};
	const auto resolution = std::min(
		float(p.device()->devicePixelRatioF() * 2),
		768.f / float(std::max(rect.width(), rect.height())));
	const auto width = std::max(1, int(std::ceil(rect.width() * resolution)));
	const auto height = std::max(1, int(std::ceil(rect.height() * resolution)));
	auto image = QImage(width, height, QImage::Format_ARGB32_Premultiplied);
	if (image.isNull()) {
		return;
	}
	image.fill(Qt::transparent);
	auto depth = std::vector<float>(
		size_t(width) * size_t(height),
		-std::numeric_limits<float>::infinity());
	const auto scale = float(std::min(rect.width() / 3.5, rect.height() / 2.9))
		* resolution;
	const auto centerX = float(width) / 2.f;
	const auto centerY = float(height) / 2.f + float(rect.height() * .035) * resolution;
	const auto light = QVector3D(-.45f, .75f, 1.f).normalized();
	for (const auto &face : _faces) {
		const auto &matrix = matrices[static_cast<int>(face.part)];
		auto points = std::array<QVector3D, 4>();
		for (auto i = 0; i != 4; ++i) {
			points[i] = matrix.map(face.points[i]);
		}
		auto normal = QVector3D::crossProduct(
			points[1] - points[0],
			points[2] - points[0]);
		if (normal.lengthSquared() < .00000001f) {
			normal = QVector3D::crossProduct(
				points[2] - points[0],
				points[3] - points[0]);
		}
		if (QVector3D::dotProduct(normal, QVector3D(0, 0, 6) - points[0]) <= 0) {
			continue;
		}
		auto vertices = std::array<Vertex, 4>();
		for (auto i = 0; i != 4; ++i) {
			const auto &point = points[i];
			const auto inverse = 1.f / (6.f - point.z());
			const auto n = matrix.mapVector(face.normals[i]).normalized();
			vertices[i] = {
				centerX + point.x() * scale * 6.f * inverse,
				centerY - point.y() * scale * 6.f * inverse,
				inverse,
				.57f + .47f * std::max(0.f, QVector3D::dotProduct(n, light)),
			};
		}
		Rasterize(image, depth, {vertices[0], vertices[1], vertices[2]}, face.color);
		Rasterize(image, depth, {vertices[0], vertices[2], vertices[3]}, face.color);
	}
	p.save();
	p.setClipRect(rect, Qt::IntersectClip);
	p.setRenderHint(QPainter::SmoothPixmapTransform);
	p.drawImage(rect, image);
	p.restore();
}

} // namespace Extera
