#pragma once

#include <QtCore/QByteArray>
#include <QtCore/QMap>
#include <QtCore/QStringList>

namespace Extera::IconPacks {

struct PackInfo {
	QString id;
	QString name;
	QString author;
	QString version;
	QStringList resources;
	int skipped = 0;
};

struct ParsedPack {
    PackInfo info;
    QMap<QString, QString> icons;
};

inline constexpr auto kMaxMetadataBytes = 256LL * 1024;
inline constexpr auto kMaxEntries = 3000U;

[[nodiscard]] QString EncodeActivePacks(const QStringList &ids);
[[nodiscard]] QStringList DecodeActivePacks(const QString &value);
[[nodiscard]] bool ValidPackId(const QString &id);
[[nodiscard]] bool SupportedImagePath(const QString &path);
[[nodiscard]] QString ZipError(const QString &message);
[[nodiscard]] bool ParseMetadata(const QByteArray &bytes, ParsedPack *parsed, QString *error);

} // namespace Extera::IconPacks
