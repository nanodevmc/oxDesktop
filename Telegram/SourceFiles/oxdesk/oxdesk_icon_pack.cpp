#include "oxdesk/oxdesk_icon_pack.h"

#include "base/algorithm.h"
#include "core/application.h"
#include "oxdesk/oxdesk_config.h"

#include <QtCore/QCoreApplication>
#include <QtCore/QDir>
#include <QtCore/QFile>
#include <QtCore/QFileInfo>
#include <QtCore/QHash>
#include <QtCore/QJsonDocument>
#include <QtCore/QJsonObject>
#include <QtCore/QMap>
#include <QtCore/QMutex>
#include <QtCore/QMutexLocker>
#include <QtCore/QRegularExpression>
#include <QtCore/QSaveFile>
#include <QtCore/QSet>
#include <QtCore/QSettings>
#include <QtCore/QStandardPaths>
#include <QtCore/QTemporaryDir>
#include <QtCore/QUuid>
#include <QtCore/QVector>
#include <QtGui/QImageReader>
#include <QtGui/QPainter>
#include <QtSvg/QSvgRenderer>
#include <QtCore/QtMath>

#include <minizip/ioapi.h>
#include <minizip/unzip.h>

#include <algorithm>
#include <cmath>
#include <array>
#include <limits>
#include <memory>
#include <utility>

namespace Extera::IconPacks {
namespace {

constexpr auto kMetadataName = "metadata.json";
constexpr auto kMaxArchiveBytes = 64LL * 1024 * 1024;
constexpr auto kMaxMetadataBytes = 256LL * 1024;
constexpr auto kMaxEntries = 3000U;
constexpr auto kMaxTotalUnpacked = 100ULL * 1024 * 1024;
constexpr auto kMaxEntryUnpacked = 10ULL * 1024 * 1024;
constexpr auto kMaxCompressionRatio = 250ULL;
constexpr auto kMaxImagePixels = 16LL * 1024 * 1024;
constexpr auto kMaxRenderedSide = 1024;
constexpr auto kMaxImageCacheBytes = 64LL * 1024 * 1024;

struct ZipEntry {
	unz64_file_pos position = {};
};

struct ParsedPack {
	PackInfo info;
	QMap<QString, QString> icons;
};

struct Archive {
	Archive() = default;
	Archive(const Archive &) = delete;
	Archive &operator=(const Archive &) = delete;
	~Archive() {
		if (zip) {
			unzClose(zip);
		}
	}

	unzFile zip = nullptr;
	QMap<QString, ZipEntry> entries;
	ParsedPack pack;
};

struct CacheEntry {
	QString packId;
	QString resourceName;
	QSize size;
	QImage image;
};

struct RegistryEntry {
	QString packId;
	QString relativePath;
};

QMutex CacheMutex;
QVector<CacheEntry> ImageCache;
QHash<QString, RegistryEntry> ActiveResourceFiles;
bool RegistryReady = false;
rpl::event_stream<> PackChanges;

#ifdef Q_OS_WIN
void MigrateLegacyPacks(const QString &path);
#endif // Q_OS_WIN

QString PacksDirectory() {
	static const auto result = [] {
		const auto path = QStandardPaths::writableLocation(
			QStandardPaths::AppDataLocation) + u"/icon_packs"_q;
#ifdef Q_OS_WIN
		MigrateLegacyPacks(path);
#endif // Q_OS_WIN
		return path;
	}();
	return result;
}

QString EncodeActivePacks(const QStringList &ids) {
	return u"v1:"_q + ids.join(QLatin1Char(','));
}

QStringList DecodeActivePacks(const QString &value) {
	if (!value.startsWith(u"v1:"_q)) {
		return {};
	}
	const auto encoded = value.mid(3);
	return encoded.isEmpty()
		? QStringList()
		: encoded.split(QLatin1Char(','), Qt::SkipEmptyParts);
}

bool SafeRelativePath(const QString &path);

bool ValidPackId(const QString &id) {
	return id.size() <= 128
		&& !id.contains(u'/')
		&& !id.contains(u',')
		&& SafeRelativePath(id);
}

#ifdef Q_OS_WIN
struct PackCopyPaths {
	QString source;
	QString destination;
};

bool CopyPackContents(const PackCopyPaths &paths) {
	const auto &[source, destination] = paths;
	const auto info = QFileInfo(source);
	if (!info.isDir() || info.isSymLink() || info.isJunction()) {
		return false;
	}
	const auto entries = QDir(source).entryInfoList(
		QDir::AllEntries | QDir::Hidden | QDir::System | QDir::NoDotAndDotDot);
	for (const auto &entry : entries) {
		if (entry.isSymLink() || entry.isJunction()) {
			return false;
		}
		const auto target = QDir(destination).filePath(entry.fileName());
		if (entry.isDir()) {
			if (!QDir().mkdir(target)
				|| !CopyPackContents({ entry.absoluteFilePath(), target })) {
				return false;
			}
		} else if (!entry.isFile() || !QFile::copy(entry.absoluteFilePath(), target)) {
			return false;
		}
	}
	return true;
}

void MigrateLegacyPacks(const QString &path) {
	const auto roaming = qEnvironmentVariable("APPDATA");
	if (roaming.isEmpty()) {
		return;
	}
	const auto legacy = QDir(roaming).filePath(u"TelegramDesktop/icon_packs"_q);
	const auto marker = QDir(path).filePath(u".legacy-imported"_q);
	if (!QFileInfo(legacy).isDir() || QFileInfo(legacy).isSymLink()
		|| QFileInfo(legacy).isJunction() || QFileInfo::exists(marker)
		|| !QDir().mkpath(path)) {
		return;
	}
	const auto entries = QDir(legacy).entryInfoList(
		QDir::Dirs | QDir::NoDotAndDotDot);
	for (const auto &entry : entries) {
		const auto id = entry.fileName();
		const auto target = QDir(path).filePath(id);
		if (!ValidPackId(id) || QFileInfo::exists(target)) {
			continue;
		}
		auto staging = QTemporaryDir(QDir(path).filePath(u".import-XXXXXX"_q));
		if (!staging.isValid()
			|| !CopyPackContents({ entry.absoluteFilePath(), staging.path() })
			|| !QDir().rename(staging.path(), target)) {
			return;
		}
		staging.setAutoRemove(false);
	}
	auto saved = QSaveFile(marker);
	if (saved.open(QIODevice::WriteOnly) && !saved.commit()) {
		return;
	}
}
#endif // Q_OS_WIN

bool ValidResourceName(const QString &name) {
	static const auto pattern = QRegularExpression(
		u"^[A-Za-z0-9_]{1,128}$"_q);
	return pattern.match(name).hasMatch();
}

bool SafeRelativePath(const QString &path) {
	if (path.isEmpty()
		|| path.startsWith(QLatin1Char('/'))
		|| path.startsWith(QLatin1Char('\\'))
		|| path.contains(QLatin1Char('\\'))
		|| path.contains(QLatin1Char(':'))
		|| path.contains(QChar::Null)
		|| QDir::isAbsolutePath(path)) {
		return false;
	}
	static const auto reservedDeviceName = QRegularExpression(
		u"^(?:CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])$"_q,
		QRegularExpression::CaseInsensitiveOption);
	const auto parts = path.split(QLatin1Char('/'), Qt::KeepEmptyParts);
	return !parts.isEmpty() && ranges::all_of(parts, [&](const QString &part) {
		if (part.isEmpty()
			|| part == u"."_q
			|| part == u".."_q
			|| part.endsWith(u'.')
			|| part.endsWith(u' ')
			|| ranges::any_of(part, [](QChar c) {
				return c.category() == QChar::Other_Control
					|| c == u'<'
					|| c == u'>'
					|| c == u'"'
					|| c == u'|'
					|| c == u'?'
					|| c == u'*';
			})) {
			return false;
		}
		const auto stem = part.section(u'.', 0, 0).trimmed();
		return !reservedDeviceName.match(stem).hasMatch();
	});
}

bool SupportedImagePath(const QString &path) {
	const auto suffix = QFileInfo(path).suffix().toLower();
	return (suffix == u"png"_q)
		|| (suffix == u"webp"_q)
		|| (suffix == u"jpg"_q)
		|| (suffix == u"jpeg"_q)
		|| (suffix == u"svg"_q);
}

QByteArray WithoutJsonComments(const QByteArray &bytes) {
	auto result = QByteArray();
	auto quoted = false;
	auto line = false;
	auto block = false;
	for (auto i = 0; i < bytes.size(); ++i) {
		const auto c = bytes[i];
		const auto next = (i + 1 < bytes.size()) ? bytes[i + 1] : '\0';
		if (line) {
			if (c == '\n' || c == '\r') {
				line = false;
				result += c;
			}
		} else if (block) {
			if (c == '*' && next == '/') {
				block = false;
				++i;
			}
		} else if (quoted) {
			result += c;
			if (c == '\\' && i + 1 < bytes.size()) {
				result += bytes[++i];
			} else if (c == '"') {
				quoted = false;
			}
		} else if (c == '"') {
			quoted = true;
			result += c;
		} else if (c == '/' && (next == '/' || next == '*')) {
			line = (next == '/');
			block = !line;
			result += ' ';
			++i;
		} else {
			result += c;
		}
	}
	return block ? QByteArray() : result;
}

bool HasUniqueJsonObjectKeys(const QByteArray &json) {
	struct Container final {
		bool object = false;
		bool expectKey = false;
		QSet<QString> keys;
	};
	auto containers = std::vector<Container>();
	for (auto i = 0; i < json.size(); ++i) {
		const auto c = json[i];
		if (c == '"') {
			const auto start = i;
			for (++i; i < json.size(); ++i) {
				if (json[i] == '\\') {
					++i;
				} else if (json[i] == '"') {
					break;
				}
			}
			if (i >= json.size()) {
				return false;
			}
			if (!containers.empty()
				&& containers.back().object
				&& containers.back().expectKey) {
				auto wrapped = QByteArray("{\"key\":")
					+ json.mid(start, i - start + 1)
					+ '}';
				const auto parsed = QJsonDocument::fromJson(wrapped);
				if (!parsed.isObject()) {
					return false;
				}
				const auto key = parsed.object().value(u"key"_q).toString();
				if (containers.back().keys.contains(key)) {
					return false;
				}
				containers.back().keys.insert(key);
				containers.back().expectKey = false;
			}
		} else if (c == '{' || c == '[') {
			if (containers.size() >= 128) {
				return false;
			}
			containers.push_back({ .object = (c == '{'), .expectKey = (c == '{') });
		} else if ((c == '}' || c == ']') && !containers.empty()) {
			containers.pop_back();
		} else if (c == ',' && !containers.empty() && containers.back().object) {
			containers.back().expectKey = true;
		}
	}
	return containers.empty();
}

QByteArray NormalizeSvg(const QByteArray &bytes) {
	if (!bytes.contains("<!DOCTYPE")) {
		return bytes;
	}
	static const auto standard = QRegularExpression(
		u"<!DOCTYPE\\s+svg\\s+PUBLIC\\s+[\"']-//W3C//DTD SVG 1\\.1//EN[\"']\\s+[\"']http://www\\.w3\\.org/Graphics/SVG/1\\.1/DTD/svg11\\.dtd[\"']\\s*>"_q);
	auto text = QString::fromUtf8(bytes);
	text.remove(standard);
	return text.toUtf8();
}

bool SafeSvg(const QByteArray &svg) {
	const auto text = QString::fromUtf8(svg);
	static const auto activeMarkup = QRegularExpression(
		u"<!\\s*(?:DOCTYPE|ENTITY)\\b|<\\s*(?:[A-Za-z_][\\w.-]*:)?(?:script|foreignObject|animate(?:Transform|Motion)?|set)\\b|<\\?xml-stylesheet\\b|\\son[a-z][\\w.-]*\\s*="_q,
		QRegularExpression::CaseInsensitiveOption);
	if (activeMarkup.match(text).hasMatch()) {
		return false;
	}
	static const auto href = QRegularExpression(
		u"(?:xlink:)?href\\s*=\\s*(?:\"([^\"]*)\"|'([^']*)')"_q,
		QRegularExpression::CaseInsensitiveOption);
	for (auto i = href.globalMatch(text); i.hasNext();) {
		const auto match = i.next();
		const auto value = (match.captured(1).isEmpty()
			? match.captured(2)
			: match.captured(1)).trimmed();
		if (!value.isEmpty()
			&& !value.startsWith(QLatin1Char('#'))
			&& !value.startsWith(u"data:image/png;base64,"_q, Qt::CaseInsensitive)
			&& !value.startsWith(u"data:image/jpeg;base64,"_q, Qt::CaseInsensitive)
			&& !value.startsWith(u"data:image/webp;base64,"_q, Qt::CaseInsensitive)) {
			return false;
		}
	}
	static const auto externalCss = QRegularExpression(
		u"url\\((?!#[A-Za-z0-9_.:-]+\\))|@import\\b"_q,
		QRegularExpression::CaseInsensitiveOption);
	return !externalCss.match(text).hasMatch();
}

QString ZipError(const QString &message) {
	return u"Invalid .icons archive: "_q + message;
}

// Minizip's default Windows fopen path conversion is locale-dependent. These
// callbacks keep the original Unicode QFile path and give minizip a binary
// seekable stream on every platform.
voidpf ZCALLBACK OpenZipFile(voidpf opaque, const void*, int mode) {
	if (mode & ZLIB_FILEFUNC_MODE_WRITE) {
		return nullptr;
	}
	const auto path = static_cast<const QString*>(opaque);
	auto file = std::make_unique<QFile>(*path);
	if (!file->open(QIODevice::ReadOnly)) {
		return nullptr;
	}
	return file.release();
}

uLong ZCALLBACK ReadZipFile(voidpf, voidpf stream, void *buffer, uLong size) {
	const auto file = static_cast<QFile*>(stream);
	const auto count = file->read(static_cast<char*>(buffer), qint64(size));
	return (count < 0) ? 0 : uLong(count);
}

uLong ZCALLBACK WriteZipFile(voidpf, voidpf, const void*, uLong) {
	return 0;
}

ZPOS64_T ZCALLBACK TellZipFile(voidpf, voidpf stream) {
	return ZPOS64_T(static_cast<QFile*>(stream)->pos());
}

long ZCALLBACK SeekZipFile(
		voidpf,
		voidpf stream,
		ZPOS64_T offset,
		int origin) {
	auto file = static_cast<QFile*>(stream);
	auto target = qint64(offset);
	switch (origin) {
	case ZLIB_FILEFUNC_SEEK_CUR:
		target += file->pos();
		break;
	case ZLIB_FILEFUNC_SEEK_END:
		target += file->size();
		break;
	case ZLIB_FILEFUNC_SEEK_SET:
		break;
	default:
		return -1;
	}
	return file->seek(target) ? 0 : -1;
}

int ZCALLBACK CloseZipFile(voidpf, voidpf stream) {
	delete static_cast<QFile*>(stream);
	return 0;
}

int ZCALLBACK ErrorZipFile(voidpf, voidpf stream) {
	return static_cast<QFile*>(stream)->error() != QFileDevice::NoError;
}

unzFile OpenZip(const QString &path) {
	auto functions = zlib_filefunc64_def();
	functions.zopen64_file = OpenZipFile;
	functions.zread_file = ReadZipFile;
	functions.zwrite_file = WriteZipFile;
	functions.ztell64_file = TellZipFile;
	functions.zseek64_file = SeekZipFile;
	functions.zclose_file = CloseZipFile;
	functions.zerror_file = ErrorZipFile;
	functions.opaque = const_cast<QString*>(&path);
	return unzOpen2_64(nullptr, &functions);
}

bool ReadCurrentEntry(
		unzFile zip,
		const ZipEntry &entry,
		quint64 limit,
		QByteArray *result) {
	if (unzGoToFilePos64(zip, &entry.position) != UNZ_OK) {
		return false;
	}
	auto info = unz_file_info64();
	if (unzGetCurrentFileInfo64(
			zip,
			&info,
			nullptr,
			0,
			nullptr,
			0,
			nullptr,
			0) != UNZ_OK
		|| info.uncompressed_size > limit
		|| info.uncompressed_size > quint64(std::numeric_limits<int>::max())) {
		return false;
	}
	if (unzOpenCurrentFile(zip) != UNZ_OK) {
		return false;
	}
	result->clear();
	result->reserve(int(info.uncompressed_size));
	auto buffer = std::array<char, size_t(32) * 1024>();
	auto ok = true;
	while (true) {
		const auto count = unzReadCurrentFile(zip, buffer.data(), unsigned(buffer.size()));
		if (count < 0) {
			ok = false;
			break;
		} else if (!count) {
			break;
		}
		if (quint64(result->size()) + quint64(count) > limit) {
			ok = false;
			break;
		}
		result->append(buffer.data(), int(count));
	}
	if (unzCloseCurrentFile(zip) != UNZ_OK) {
		ok = false;
	}
	return ok && quint64(result->size()) == info.uncompressed_size;
}

bool ParseMetadata(const QByteArray &bytes, ParsedPack *parsed, QString *error) {
	if (bytes.isEmpty() || bytes.size() > kMaxMetadataBytes) {
		*error = ZipError(u"metadata.json is missing, empty, or too large."_q);
		return false;
	}
	const auto json = WithoutJsonComments(bytes);
	if (json.isEmpty() || !HasUniqueJsonObjectKeys(json)) {
		*error = ZipError(u"metadata.json contains duplicate keys or malformed strings."_q);
		return false;
	}
	auto parseError = QJsonParseError();
	const auto document = QJsonDocument::fromJson(json, &parseError);
	if (parseError.error != QJsonParseError::NoError || !document.isObject()) {
		*error = ZipError(u"metadata.json is not a valid JSON object."_q);
		return false;
	}
	const auto root = document.object();
	const auto packName = root.value(u"packName"_q).toString().trimmed();
	const auto packId = root.value(u"packId"_q).toString().trimmed();
	const auto author = root.value(u"author"_q).toString(u"Unknown"_q).trimmed();
	const auto version = root.value(u"version"_q).toString(u"1.0"_q).trimmed();
	const auto iconsValue = root.value(u"icons"_q);
	if (!ValidPackId(packId)
		|| packName.isEmpty()
		|| packName.size() > 128
		|| author.size() > 128
		|| version.size() > 64
		|| !iconsValue.isObject()
		|| iconsValue.toObject().isEmpty()) {
		*error = ZipError(u"metadata.json has invalid pack fields."_q);
		return false;
	}
	parsed->info.id = packId;
	parsed->info.name = packName;
	parsed->info.author = author.isEmpty() ? u"Unknown"_q : author;
	parsed->info.version = version.isEmpty() ? u"1.0"_q : version;
	const auto icons = iconsValue.toObject();
	if (icons.size() > int(kMaxEntries)) {
		*error = ZipError(u"metadata.json contains too many icons."_q);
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
			*error = ZipError(u"metadata.json contains an invalid icon mapping."_q);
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

bool BuildArchiveIndex(const QString &path, Archive *archive, QString *error) {
	const auto fileInfo = QFileInfo(path);
	if (!fileInfo.isFile()
		|| fileInfo.size() <= 0
		|| fileInfo.size() > kMaxArchiveBytes) {
		*error = ZipError(u"archive file size is outside the supported range."_q);
		return false;
	}
	auto zip = OpenZip(fileInfo.absoluteFilePath());
	if (!zip) {
		*error = ZipError(u"file is not a readable ZIP archive."_q);
		return false;
	}
	archive->zip = zip;
	auto global = unz_global_info64();
	if (unzGetGlobalInfo64(zip, &global) != UNZ_OK
		|| global.number_entry == 0
		|| global.number_entry > kMaxEntries) {
		*error = ZipError(u"archive entry count is invalid."_q);
		return false;
	}
	quint64 totalUnpacked = 0;
	auto archivePaths = QSet<QString>();
	auto status = unzGoToFirstFile(zip);
	for (quint64 index = 0; index != global.number_entry; ++index) {
		if (status != UNZ_OK) {
			*error = ZipError(u"archive directory is corrupted."_q);
			return false;
		}
		auto info = unz_file_info64();
		if (unzGetCurrentFileInfo64(
				zip,
				&info,
				nullptr,
				0,
				nullptr,
				0,
				nullptr,
				0) != UNZ_OK
			|| info.size_filename == 0
			|| info.size_filename > 1024
			|| info.compressed_size > quint64(fileInfo.size())
			|| info.uncompressed_size > kMaxEntryUnpacked) {
			*error = ZipError(u"archive contains an invalid or oversized entry."_q);
			return false;
		}
		auto nameBytes = QByteArray(int(info.size_filename) + 1, Qt::Uninitialized);
		if (unzGetCurrentFileInfo64(
				zip,
				&info,
				nameBytes.data(),
				unsigned(nameBytes.size()),
				nullptr,
				0,
				nullptr,
				0) != UNZ_OK) {
			*error = ZipError(u"archive filename could not be read."_q);
			return false;
		}
		const auto rawName = QByteArray(nameBytes.constData(), int(info.size_filename));
		const auto name = QString::fromUtf8(rawName);
		const auto directory = name.endsWith(QLatin1Char('/'));
		const auto safeName = directory
			? name.left(name.size() - 1)
			: name;
		const auto rawSafeName = directory
			? rawName.left(rawName.size() - 1)
			: rawName;
		if (safeName.toUtf8() != rawSafeName
			|| !SafeRelativePath(safeName)) {
			*error = ZipError(u"archive contains an unsafe path."_q);
			return false;
		}
		const auto mode = (info.external_fa >> 16) & 0170000;
		if ((mode != 0)
			&& (mode != 0100000)
			&& (mode != 0040000)) {
			*error = ZipError(u"links and special filesystem entries are not allowed in icon packs."_q);
			return false;
		}
		if ((directory && mode == 0100000)
			|| (!directory && mode == 0040000)) {
			*error = ZipError(u"archive entry type does not match its path."_q);
			return false;
		}
		if (info.uncompressed_size > 0
			&& (info.compressed_size == 0
				|| info.uncompressed_size
					> info.compressed_size * kMaxCompressionRatio)) {
			*error = ZipError(u"archive compression ratio exceeds the safety limit."_q);
			return false;
		}
		if (totalUnpacked > kMaxTotalUnpacked - info.uncompressed_size) {
			*error = ZipError(u"archive expands beyond the safety limit."_q);
			return false;
		}
		totalUnpacked += info.uncompressed_size;
		const auto duplicateKey = safeName.toCaseFolded();
		if (archivePaths.contains(duplicateKey)) {
			*error = ZipError(u"archive contains duplicate or case-colliding paths."_q);
			return false;
		}
		archivePaths.insert(duplicateKey);
		if (!directory) {
			auto entry = ZipEntry();
			if (unzGetFilePos64(zip, &entry.position) != UNZ_OK) {
				*error = ZipError(u"archive entry position could not be read."_q);
				return false;
			}
			archive->entries.insert(duplicateKey, entry);
		}
		status = unzGoToNextFile(zip);
	}
	const auto manifest = archive->entries.constFind(QString::fromLatin1(kMetadataName));
	if (manifest == archive->entries.cend()) {
		*error = ZipError(u"root metadata.json is missing."_q);
		return false;
	}
	QByteArray metadata;
	if (!ReadCurrentEntry(zip, manifest.value(), kMaxMetadataBytes, &metadata)
		|| !ParseMetadata(metadata, &archive->pack, error)) {
		if (error->isEmpty()) {
			*error = ZipError(u"metadata.json could not be read."_q);
		}
		return false;
	}
	for (auto i = archive->pack.icons.begin(); i != archive->pack.icons.end();) {
		const auto entry = archive->entries.constFind(i.value().toCaseFolded());
		if (entry == archive->entries.cend()) {
			i = archive->pack.icons.erase(i);
			++archive->pack.info.skipped;
		} else {
			++i;
		}
	}
	if (archive->pack.icons.isEmpty()) {
		*error = ZipError(u"no icon files referenced by metadata.json were found."_q);
		return false;
	}
	archive->pack.info.resources = archive->pack.icons.keys();
	return true;
}

QByteArray MetadataBytes(const ParsedPack &pack) {
	auto root = QJsonObject();
	root.insert(u"schemaVersion"_q, 1);
	root.insert(u"packName"_q, pack.info.name);
	root.insert(u"packId"_q, pack.info.id);
	root.insert(u"author"_q, pack.info.author);
	root.insert(u"version"_q, pack.info.version);
	auto icons = QJsonObject();
	for (auto i = pack.icons.cbegin(); i != pack.icons.cend(); ++i) {
		icons.insert(i.key(), i.value());
	}
	root.insert(u"icons"_q, icons);
	return QJsonDocument(root).toJson(QJsonDocument::Indented);
}

QString PackDirectory(const QString &id) {
	return QDir(PacksDirectory()).filePath(id);
}

bool RenameSibling(const QString &from, const QString &to) {
	const auto parent = QFileInfo(from).absolutePath();
	return parent == QFileInfo(to).absolutePath()
		&& QDir(parent).rename(QFileInfo(from).fileName(), QFileInfo(to).fileName());
}

bool IsInstalled(const QString &id) {
	const auto directory = QFileInfo(PackDirectory(id));
	const auto metadata = QFileInfo(
		QDir(directory.absoluteFilePath()).filePath(u"metadata.json"_q));
	return ValidPackId(id)
		&& directory.isDir()
		&& !directory.isSymLink()
		&& metadata.isFile()
		&& !metadata.isSymLink();
}

bool LoadInstalledPack(const QString &id, ParsedPack *pack, bool checkFiles = true) {
	if (!IsInstalled(id)) {
		return false;
	}
	QFile file(PackDirectory(id) + u"/metadata.json"_q);
	if (!file.open(QIODevice::ReadOnly) || file.size() > kMaxMetadataBytes) {
		return false;
	}
	QString error;
	if (!ParseMetadata(file.readAll(), pack, &error) || pack->info.id != id) {
		return false;
	}
	// Resolve checks the canonical path on demand. Only destructive operations
	// need to verify the whole existing installation up front.
	if (!checkFiles) {
		return true;
	}
	const auto root = QFileInfo(PackDirectory(id)).canonicalFilePath() + u'/';
	for (auto i = pack->icons.cbegin(); i != pack->icons.cend(); ++i) {
		const auto path = QFileInfo(QDir(PackDirectory(id)).filePath(i.value())).canonicalFilePath();
		if (path.isEmpty() || !path.startsWith(root, Qt::CaseSensitive) || !QFileInfo(path).isFile()) {
			return false;
		}
	}
	return true;
}

void EnsureRegistry() {
	if (RegistryReady) {
		return;
	}
	ActiveResourceFiles.clear();
	const auto requested = ActivePacks();
	for (const auto &id : requested) {
		auto pack = ParsedPack();
		if (!ValidPackId(id) || !LoadInstalledPack(id, &pack, false)) {
			continue;
		}
		for (auto i = pack.icons.cbegin(); i != pack.icons.cend(); ++i) {
			const auto key = i.key().toCaseFolded();
			if (!ActiveResourceFiles.contains(key)) {
				ActiveResourceFiles.insert(key, { id, i.value() });
			}
		}
	}
	RegistryReady = true;
}

void NotifyChanged() {
	crl::on_main(&Core::App(), [] {
		PackChanges.fire({});
	});
}

bool SaveEntry(const Archive &archive, const QString &name, const QString &root) {
	QByteArray bytes;
	const auto entry = archive.entries.constFind(name.toCaseFolded());
	if (entry == archive.entries.cend()
		|| !ReadCurrentEntry(archive.zip, entry.value(), kMaxEntryUnpacked, &bytes)) {
		return false;
	}
	if (QFileInfo(name).suffix().compare(u"svg"_q, Qt::CaseInsensitive) == 0) {
		bytes = NormalizeSvg(bytes);
		if (!SafeSvg(bytes)) {
			return false;
		}
	}
	const auto destination = QDir(root).filePath(name);
	const auto parent = QFileInfo(destination).absolutePath();
	if (!QDir().mkpath(parent)) {
		return false;
	}
	// The entire staging directory is published by rename after extraction.
	auto file = QFile(destination);
	return file.open(QIODevice::WriteOnly | QIODevice::NewOnly)
		&& file.write(bytes) == bytes.size()
		&& file.flush();
}

bool ExtractPack(const Archive &archive, const QString &target, QString *error) {
	auto saved = QSet<QString>();
	for (auto i = archive.pack.icons.cbegin(); i != archive.pack.icons.cend(); ++i) {
		if (saved.contains(i.value())) {
			continue;
		}
		saved.insert(i.value());
		if (!SaveEntry(archive, i.value(), target)) {
			*error = ZipError(u"icon data could not be extracted safely."_q);
			return false;
		}
	}
	auto metadata = QSaveFile(QDir(target).filePath(QString::fromLatin1(kMetadataName)));
	const auto serialized = MetadataBytes(archive.pack);
	if (!metadata.open(QIODevice::WriteOnly)
		|| metadata.write(serialized) != serialized.size()
		|| !metadata.commit()) {
		*error = u"Icon pack metadata could not be stored."_q;
		return false;
	}
	return true;
}

QImage DecodeIcon(const QString &path, QSize target) {
	if (target.isEmpty()) {
		target = QSize(96, 96);
	}
	if (target.width() <= 0
		|| target.height() <= 0
		|| target.width() > kMaxRenderedSide
		|| target.height() > kMaxRenderedSide) {
		return {};
	}
	const auto suffix = QFileInfo(path).suffix().toLower();
	if (suffix == u"svg"_q) {
		auto file = QFile(path);
		if (!file.open(QIODevice::ReadOnly)
			|| file.size() > kMaxEntryUnpacked) {
			return {};
		}
		const auto bytes = NormalizeSvg(file.readAll());
		if (!SafeSvg(bytes)) {
			return {};
		}
		auto renderer = QSvgRenderer(bytes);
		if (!renderer.isValid()) {
			return {};
		}
		auto result = QImage(target, QImage::Format_ARGB32_Premultiplied);
		result.fill(Qt::transparent);
		auto painter = QPainter(&result);
		renderer.render(&painter, QRectF(QPointF(0, 0), QSizeF(target)));
		return result;
	}
	auto reader = QImageReader(path);
	const auto source = reader.size();
	if (!source.isValid()
		|| qint64(source.width()) * source.height() > kMaxImagePixels) {
		return {};
	}
	reader.setAutoTransform(true);
	reader.setScaledSize(source.scaled(target, Qt::KeepAspectRatio));
	const auto image = reader.read();
	return image.isNull()
		? QImage()
		: image.scaled(target, Qt::KeepAspectRatio, Qt::SmoothTransformation);
}

QStringList NormalizeActive(const QStringList &requested) {
	auto result = QStringList();
	for (const auto &id : requested) {
		if (ValidPackId(id) && !result.contains(id) && IsInstalled(id)) {
			result.push_back(id);
		}
	}
	return result;
}

} // namespace

OperationResult Inspect(const QString &archivePath) {
	auto archive = Archive();
	auto error = QString();
	if (!BuildArchiveIndex(archivePath, &archive, &error)) {
		return { .error = std::move(error) };
	}
	return { .pack = archive.pack.info };
}

OperationResult Install(const QString &archivePath) {
	auto archive = Archive();
	auto error = QString();
	if (!BuildArchiveIndex(archivePath, &archive, &error)) {
		return { .error = std::move(error) };
	}
	const auto parentPath = PacksDirectory();
	if (!QDir().mkpath(parentPath)) {
		return { .error = u"Icon pack storage directory could not be created."_q };
	}
	const auto id = archive.pack.info.id;
	const auto suffix = QUuid::createUuid().toString(QUuid::WithoutBraces);
	const auto staging = QDir(parentPath).filePath(u"."_q + id + u".install-"_q + suffix);
	const auto backup = QDir(parentPath).filePath(u"."_q + id + u".backup-"_q + suffix);
	if (!QDir().mkpath(staging)) {
		return { .error = u"Temporary icon pack directory could not be created."_q };
	}
	if (!ExtractPack(archive, staging, &error)) {
		QDir(staging).removeRecursively();
		return { .error = std::move(error) };
	}
	const auto target = PackDirectory(id);
	const auto hasOld = QFileInfo(target).exists();
	if (hasOld) {
		auto previous = ParsedPack();
		if (!LoadInstalledPack(id, &previous)) {
			QDir(staging).removeRecursively();
			return { .error = u"The existing path is not a valid icon pack owned by this manager."_q };
		}
	}
	if (hasOld && !RenameSibling(target, backup)) {
		QDir(staging).removeRecursively();
		return { .error = u"The existing icon pack could not be backed up."_q };
	}
	if (!RenameSibling(staging, target)) {
		if (hasOld) {
			RenameSibling(backup, target);
		}
		QDir(staging).removeRecursively();
		return { .error = u"The new icon pack could not be installed."_q };
	}
	if (hasOld) {
		QDir(backup).removeRecursively();
	}
	ClearCache();
	NotifyChanged();
	return { .pack = archive.pack.info };
}

std::vector<PackInfo> Installed() {
	auto result = std::vector<PackInfo>();
	const auto directory = QDir(PacksDirectory());
	for (const auto &entry : directory.entryInfoList(
			QDir::Dirs | QDir::NoDotAndDotDot | QDir::Hidden)) {
		auto parsed = ParsedPack();
		if (LoadInstalledPack(entry.fileName(), &parsed, false)) {
			result.push_back(std::move(parsed.info));
		}
	}
	std::ranges::sort(result, {}, &PackInfo::name);
	return result;
}

QStringList ActivePacks() {
	auto &config = Extera::Config::Instance();
	const auto stored = config.stringValue(u"plugins_icon_packs_active"_q);
	if (stored.startsWith(u"v1:"_q)) {
		return NormalizeActive(DecodeActivePacks(stored));
	}
	// Migrate the old QSettings value once. A version prefix distinguishes an
	// intentionally empty active list from a profile that has not migrated yet.
	QSettings settings;
	auto legacy = NormalizeActive(settings.value(u"extera/icons/activePacks"_q).toStringList());
#ifdef Q_OS_WIN
	if (legacy.isEmpty()) {
		const auto previous = QSettings(
			QSettings::NativeFormat,
			QSettings::UserScope,
			QCoreApplication::organizationName(),
			u"TelegramDesktop"_q);
		legacy = NormalizeActive(previous.value(u"extera/icons/activePacks"_q).toStringList());
	}
#endif // Q_OS_WIN
	if (!config.setNow(
			u"plugins_icon_packs_active"_q,
			EncodeActivePacks(legacy))) {
		return {};
	}
	return legacy;
}

bool SetActivePacks(const QStringList& ids) {
	const auto active = NormalizeActive(ids);
	if (active.size() != ids.size()) {
		return false;
	}
	if (!Extera::Config::Instance().setNow(
			u"plugins_icon_packs_active"_q,
			EncodeActivePacks(active))) {
		return false;
	}
	ClearCache();
	NotifyChanged();
	return true;
}

bool SetPackActive(const QString &id, bool active) {
	if (!ValidPackId(id) || !IsInstalled(id)) {
		return false;
	}
	auto ids = ActivePacks();
	ids.removeAll(id);
	if (active) {
		ids.prepend(id);
	}
	return SetActivePacks(ids);
}

bool Remove(const QString &id) {
	if (!ValidPackId(id)) {
		return false;
	}
	const auto target = PackDirectory(id);
	if (!QFileInfo(target).exists()) {
		return true;
	}
	auto pack = ParsedPack();
	if (!LoadInstalledPack(id, &pack)) {
		return false;
	}
	const auto backup = target + u".remove-"_q
		+ QUuid::createUuid().toString(QUuid::WithoutBraces);
	if (!RenameSibling(target, backup)) {
		return false;
	}
	auto ids = ActivePacks();
	ids.removeAll(id);
	const auto saved = SetActivePacks(ids);
	if (!saved) {
		RenameSibling(backup, target);
		return false;
	}
	QDir(backup).removeRecursively();
	ClearCache();
	NotifyChanged();
	return true;
}

QImage Resolve(const QString &resourceName, QSize targetSize) {
	if (!ValidResourceName(resourceName)) {
		return {};
	}
	const auto key = resourceName.toCaseFolded();
	const auto cacheSize = targetSize.isEmpty() ? QSize(96, 96) : targetSize;
	RegistryEntry resolved;
	{
		const auto lock = QMutexLocker(&CacheMutex);
		EnsureRegistry();
		const auto cached = ranges::find_if(ImageCache, [&](const CacheEntry &entry) {
			return entry.resourceName == key && entry.size == cacheSize;
		});
		if (cached != ImageCache.cend()) {
			return cached->image;
		}
		const auto found = ActiveResourceFiles.constFind(key);
		if (found == ActiveResourceFiles.cend()) {
			return {};
		}
		resolved = found.value();
	}
	const auto packRoot = QFileInfo(PackDirectory(resolved.packId)).canonicalFilePath();
	const auto path = QFileInfo(
		QDir(packRoot).filePath(resolved.relativePath)).canonicalFilePath();
	if (packRoot.isEmpty()
		|| path.isEmpty()
		|| !path.startsWith(packRoot + u'/', Qt::CaseSensitive)
		|| !QFileInfo(path).isFile()) {
		return {};
	}
	auto image = DecodeIcon(path, cacheSize);
	if (image.isNull()) {
		return {};
	}
	{
		const auto lock = QMutexLocker(&CacheMutex);
		auto imageCacheBytes = qint64(0);
		for (const auto &entry : ImageCache) {
			imageCacheBytes += entry.image.sizeInBytes();
		}
		while (!ImageCache.isEmpty()
			&& (ImageCache.size() >= 512
				|| imageCacheBytes + image.sizeInBytes() > kMaxImageCacheBytes)) {
			imageCacheBytes -= ImageCache.front().image.sizeInBytes();
			ImageCache.removeFirst();
		}
		ImageCache.push_back({ resolved.packId, key, cacheSize, image });
	}
	return image;
}

bool Paint(QPainter &painter, const QString &resourceName, const QRectF &target) {
	if (!target.isValid() || target.isEmpty()) {
		return false;
	}
	const auto dpr = painter.device() ? painter.device()->devicePixelRatioF() : 1.0;
	const auto size = QSize(
		std::clamp(int(std::ceil(target.width() * dpr)), 1, kMaxRenderedSide),
		std::clamp(int(std::ceil(target.height() * dpr)), 1, kMaxRenderedSide));
	const auto image = Resolve(resourceName, size);
	if (image.isNull()) {
		return false;
	}
	painter.drawImage(target, image);
	return true;
}

void ClearCache() {
	const auto lock = QMutexLocker(&CacheMutex);
	ImageCache.clear();
	ActiveResourceFiles.clear();
	RegistryReady = false;
}

rpl::producer<> Changes() {
	return PackChanges.events();
}

} // namespace Extera::IconPacks

