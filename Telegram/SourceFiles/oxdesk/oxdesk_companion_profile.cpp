#include "oxdesk/oxdesk_companion_profile.h"

#include <QtCore/QCryptographicHash>
#include <QtCore/QJsonDocument>
#include <QtCore/QJsonObject>

namespace Extera {

bool ReadAppearance(
		const QByteArray &bytes,
		quint64 id,
		BadgeKind kind,
		CompanionAppearance &result) {
	if (bytes.size() > kMaxProfileBytes) {
		return false;
	}
	const auto root = QJsonDocument::fromJson(bytes).object();
	if (root.value(QStringLiteral("version")).toInt() != 1
		|| root.value(QStringLiteral("id")).toString() != QString::number(id)
		|| root.value(QStringLiteral("role")).toString() != CompanionRole(kind)) {
		return false;
	}
	const auto value = root.value(QStringLiteral("appearance")).toObject();
	const auto motion = value.value(QStringLiteral("motion"));
	if (!motion.isBool()) {
		return false;
	}
	auto parsed = CompanionAppearance{
		.model = value.value(QStringLiteral("model")).toInt(-1),
		.outfit = value.value(QStringLiteral("outfit")).toInt(-1),
		.palette = value.value(QStringLiteral("palette")).toInt(-1),
		.customColor = value.value(QStringLiteral("color")).toInt(-2),
		.motion = motion.toBool(),
		.size = value.value(QStringLiteral("size")).toInt(-1),
	};
	if (!CompanionAllowed(kind, parsed)) {
		return false;
	}
	result = parsed;
	return true;
}

QByteArray GitBlobHash(const QByteArray &bytes) {
	return QCryptographicHash::hash(
		QByteArray("blob ") + QByteArray::number(bytes.size()) + '\0' + bytes,
		QCryptographicHash::Sha1).toHex();
}

bool ValidCompanionFile(const QByteArray &bytes, quint64 id) {
	if (bytes.isEmpty() || bytes.size() > kMaxProfileBytes) {
		return false;
	}
	const auto root = QJsonDocument::fromJson(bytes).object();
	return root.value(QStringLiteral("version")).toInt() == 1
		&& root.value(QStringLiteral("id")).toString() == QString::number(id)
		&& !root.value(QStringLiteral("role")).toString().isEmpty()
		&& root.value(QStringLiteral("appearance")).isObject();
}

} // namespace Extera
