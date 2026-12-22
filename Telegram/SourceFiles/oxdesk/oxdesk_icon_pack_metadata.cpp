#include "oxdesk/oxdesk_icon_pack_metadata.h"
#include "oxdesk/oxdesk_icon_pack_validation.h"

#include <QtCore/QFileInfo>
#include <QtCore/QHash>
#include <QtCore/QJsonDocument>
#include <QtCore/QJsonObject>
#include <QtCore/QSet>

namespace Extera::IconPacks {

using namespace Validation;

QString EncodeActivePacks(const QStringList &ids) {
	return QStringLiteral("v1:") + ids.join(QLatin1Char(','));
}

QStringList DecodeActivePacks(const QString &value) {
	if (!value.startsWith(QStringLiteral("v1:"))) {
		return {};
	}
	const auto encoded = value.mid(3);
	return encoded.isEmpty()
		? QStringList()
		: encoded.split(QLatin1Char(','), Qt::SkipEmptyParts);
}


bool ValidPackId(const QString &id) {
	return id.size() <= 128
		&& !id.contains(u'/')
		&& !id.contains(u',')
		&& SafeRelativePath(id);
}

bool SupportedImagePath(const QString &path) {
	const auto suffix = QFileInfo(path).suffix().toLower();
	return (suffix == QStringLiteral("png"))
		|| (suffix == QStringLiteral("webp"))
		|| (suffix == QStringLiteral("jpg"))
		|| (suffix == QStringLiteral("jpeg"))
		|| (suffix == QStringLiteral("svg"));
}

QString ZipError(const QString &message) {
	return QStringLiteral("Invalid .icons archive: ") + message;
}

bool ParseMetadata(const QByteArray &bytes, ParsedPack *parsed, QString *error) {
	if (bytes.isEmpty() || bytes.size() > kMaxMetadataBytes) {
		*error = ZipError(QStringLiteral("metadata.json is missing, empty, or too large."));
		return false;
	}
	const auto json = WithoutJsonComments(bytes);
	if (json.isEmpty() || !HasUniqueJsonObjectKeys(json)) {
		*error = ZipError(QStringLiteral("metadata.json contains duplicate keys or malformed strings."));
		return false;
	}
	auto parseError = QJsonParseError();
	const auto document = QJsonDocument::fromJson(json, &parseError);
	if (parseError.error != QJsonParseError::NoError || !document.isObject()) {
		*error = ZipError(QStringLiteral("metadata.json is not a valid JSON object."));
		return false;
	}
	const auto root = document.object();
	const auto packName = root.value(QStringLiteral("packName")).toString().trimmed();
	const auto packId = root.value(QStringLiteral("packId")).toString().trimmed();
	const auto author = root.value(QStringLiteral("author")).toString(QStringLiteral("Unknown")).trimmed();
	const auto version = root.value(QStringLiteral("version")).toString(QStringLiteral("1.0")).trimmed();
	const auto iconsValue = root.value(QStringLiteral("icons"));
	if (!ValidPackId(packId)
		|| packName.isEmpty()
		|| packName.size() > 128
		|| author.size() > 128
		|| version.size() > 64
		|| !iconsValue.isObject()
		|| iconsValue.toObject().isEmpty()) {
		*error = ZipError(QStringLiteral("metadata.json has invalid pack fields."));
		return false;
	}
	parsed->info.id = packId;
	parsed->info.name = packName;
	parsed->info.author = author.isEmpty() ? QStringLiteral("Unknown") : author;
	parsed->info.version = version.isEmpty() ? QStringLiteral("1.0") : version;
	const auto icons = iconsValue.toObject();
	if (icons.size() > int(kMaxEntries)) {
		*error = ZipError(QStringLiteral("metadata.json contains too many icons."));
		return false;
	}
	auto resourceNames = QSet<QString>();
	auto paths = QHash<QString, QString>();
	for (auto i = icons.begin(); i != icons.end(); ++i) {
		const auto name = i.key();
		const auto path = i.value().toString();
		if (!ValidResourceName(name)
			|| resourceNames.contains(name.toCaseFolded())
			|| !SafeRelativePath(path)
			|| !SupportedImagePath(path)) {
			*error = ZipError(QStringLiteral("metadata.json contains an invalid icon mapping."));
			return false;
		}
		resourceNames.insert(name.toCaseFolded());
		const auto normalized = path.toCaseFolded();
		if (!paths.contains(normalized)) {
			paths.insert(normalized, path);
		}
		parsed->icons.insert(name, paths.value(normalized));
	}
	parsed->info.resources = parsed->icons.keys();
	return true;
}

} // namespace Extera::IconPacks
