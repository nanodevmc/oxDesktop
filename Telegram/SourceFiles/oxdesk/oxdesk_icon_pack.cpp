#include "oxdesk/oxdesk_icon_pack.h"
#include "oxdesk/oxdesk_icon_pack_validation.h"
#include "oxdesk/oxdesk_icon_pack_metadata.h"

#include "base/algorithm.h"
#include "core/application.h"
#include "oxdesk/oxdesk_config.h"

#include <QtCore/QCoreApplication>
#include <QtCore/QBuffer>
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

using Validation::ValidResourceName;
using Validation::SafeRelativePath;
using Validation::WithoutJsonComments;
using Validation::HasUniqueJsonObjectKeys;
using Validation::NormalizeSvg;
using Validation::SafeSvg;

constexpr auto kMetadataName = "metadata.json";
constexpr auto kMaxTotalUnpacked = 100ULL * 1024 * 1024;
constexpr auto kMaxEntryUnpacked = 10ULL * 1024 * 1024;
constexpr auto kMaxCompressionRatio = 250ULL;
constexpr auto kMaxImagePixels = 16LL * 1024 * 1024;
constexpr auto kMaxRenderedSide = 1024;
constexpr auto kMaxImageCacheBytes = 64LL * 1024 * 1024;

struct ZipEntry {
	unz64_file_pos position = {};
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
quint64 CacheGeneration = 0;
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

// Minizip's default Windows fopen path conversion is locale-dependent. These
// callbacks keep the original Unicode QFile path and give minizip a binary
// seekable stream on every platform.
voidpf ZCALLBACK OpenZipFile(voidpf, const void *filename, int mode) {
	if (!filename || (mode & ZLIB_FILEFUNC_MODE_WRITE)) {
		return nullptr;
	}
	const auto path = static_cast<const QString*>(filename);
	auto file = std::make_unique<QFile>(*path);
	if (!file->open(QIODevice::ReadOnly)) {
		return nullptr;
	}
	return static_cast<QIODevice*>(file.release());
}

voidpf ZCALLBACK OpenZipBytes(voidpf, const void *data, int mode) {
	if (!data || (mode & ZLIB_FILEFUNC_MODE_WRITE)) {
		return nullptr;
	}
	auto buffer = std::make_unique<QBuffer>();
	buffer->setData(*static_cast<const QByteArray*>(data));
	return buffer->open(QIODevice::ReadOnly)
		? static_cast<QIODevice*>(buffer.release())
		: nullptr;
}

// NOLINTNEXTLINE(bugprone-easily-swappable-parameters) minizip callback ABI.
uLong ZCALLBACK ReadZipFile(voidpf, voidpf stream, void *buffer, uLong size) {
	const auto file = static_cast<QIODevice*>(stream);
	if (!file || !buffer) {
		return 0;
	}
	const auto count = file->read(static_cast<char*>(buffer), qint64(size));
	return (count < 0) ? 0 : uLong(count);
}

uLong ZCALLBACK WriteZipFile(voidpf, voidpf, const void*, uLong) {
	return 0;
}

ZPOS64_T ZCALLBACK TellZipFile(voidpf, voidpf stream) {
	const auto file = static_cast<QIODevice*>(stream);
	const auto position = file ? file->pos() : -1;
	return (position < 0) ? ZPOS64_T(-1) : ZPOS64_T(position);
}

long ZCALLBACK SeekZipFile(
		voidpf,
		voidpf stream,
		// NOLINTNEXTLINE(bugprone-easily-swappable-parameters) minizip callback ABI.
		ZPOS64_T offset,
		int origin) {
	auto file = static_cast<QIODevice*>(stream);
	if (!file) {
		return -1;
	}
	const auto delta = qint64(offset);
	auto base = qint64(0);
	switch (origin) {
	case ZLIB_FILEFUNC_SEEK_CUR:
		base = file->pos();
		break;
	case ZLIB_FILEFUNC_SEEK_END:
		base = file->size();
		break;
	case ZLIB_FILEFUNC_SEEK_SET:
		break;
	default:
		return -1;
	}
	if (base < 0 || delta < -base
		|| delta > std::numeric_limits<qint64>::max() - base) {
		return -1;
	}
	return file->seek(base + delta) ? 0 : -1;
}

int ZCALLBACK CloseZipFile(voidpf, voidpf stream) {
	delete static_cast<QIODevice*>(stream);
	return 0;
}

int ZCALLBACK ErrorZipFile(voidpf, voidpf stream) {
	const auto file = static_cast<QIODevice*>(stream);
	const auto disk = qobject_cast<QFileDevice*>(file);
	return !file || (disk && disk->error() != QFileDevice::NoError);
}

unzFile OpenZip(const void *source, bool memory) {
	auto functions = zlib_filefunc64_def();
	functions.zopen64_file = memory ? OpenZipBytes : OpenZipFile;
	functions.zread_file = ReadZipFile;
	functions.zwrite_file = WriteZipFile;
	functions.ztell64_file = TellZipFile;
	functions.zseek64_file = SeekZipFile;
	functions.zclose_file = CloseZipFile;
	functions.zerror_file = ErrorZipFile;
	return unzOpen2_64(source, &functions);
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

bool IndexArchive(unzFile zip, qint64 size, Archive *archive, QString *error) {
	if (size <= 0 || size > kMaxArchiveBytes) {
		*error = ZipError(u"archive file size is outside the supported range."_q);
		if (zip) {
			unzClose(zip);
		}
		return false;
	}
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
			|| info.compressed_size > quint64(size)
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

bool BuildArchiveIndex(const QString &path, Archive *archive, QString *error) {
	const auto info = QFileInfo(path);
	if (!info.isFile() || info.size() <= 0 || info.size() > kMaxArchiveBytes) {
		*error = ZipError(u"archive file size is outside the supported range."_q);
		return false;
	}
	const auto absolute = info.absoluteFilePath();
	return IndexArchive(OpenZip(&absolute, false), info.size(), archive, error);
}

bool BuildArchiveIndex(const QByteArray &bytes, Archive *archive, QString *error) {
	if (bytes.isEmpty() || bytes.size() > kMaxArchiveBytes) {
		*error = ZipError(u"archive file size is outside the supported range."_q);
		return false;
	}
	return IndexArchive(OpenZip(&bytes, true), bytes.size(), archive, error);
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
		renderer.setAspectRatioMode(Qt::KeepAspectRatio);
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

OperationResult Inspect(const QByteArray &bytes) {
	auto archive = Archive();
	auto error = QString();
	if (!BuildArchiveIndex(bytes, &archive, &error)) {
		return { .error = std::move(error) };
	}
	return { .pack = archive.pack.info };
}

static OperationResult InstallArchive(Archive &archive) {
	auto error = QString();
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
			if (!RenameSibling(backup, target)) {
				QDir(staging).removeRecursively();
				return { .error = u"Icon pack restoration failed. Backup: "_q + backup };
			}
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

OperationResult Install(const QString &archivePath) {
	auto archive = Archive();
	auto error = QString();
	if (!BuildArchiveIndex(archivePath, &archive, &error)) {
		return { .error = std::move(error) };
	}
	return InstallArchive(archive);
}

OperationResult Install(const QByteArray &bytes) {
	auto archive = Archive();
	auto error = QString();
	if (!BuildArchiveIndex(bytes, &archive, &error)) {
		return { .error = std::move(error) };
	}
	return InstallArchive(archive);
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
	if (!LoadInstalledPack(id, &pack, false)) {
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
	auto generation = quint64();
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
		generation = CacheGeneration;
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
		if (generation != CacheGeneration) {
			return {};
		}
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
	const auto inset = std::min(target.width(), target.height()) / 12.;
	const auto box = target.adjusted(inset, inset, -inset, -inset);
	const auto dpr = painter.device() ? painter.device()->devicePixelRatioF() : 1.0;
	const auto size = QSize(
		std::clamp(int(std::ceil(box.width() * dpr)), 1, kMaxRenderedSide),
		std::clamp(int(std::ceil(box.height() * dpr)), 1, kMaxRenderedSide));
	const auto image = Resolve(resourceName, size);
	if (image.isNull()) {
		return false;
	}
	// Icon packs may include uneven transparent margins around otherwise
	// centered glyphs. Fit the visible pixels so the icon stays centered in the
	// same button geometry as the built-in icon.
	auto visible = QRect(QPoint(), image.size());
	auto left = image.width();
	auto top = image.height();
	auto right = -1;
	auto bottom = -1;
	for (auto y = 0; y != image.height(); ++y) {
		for (auto x = 0; x != image.width(); ++x) {
			if (qAlpha(image.pixel(x, y)) <= 8) {
				continue;
			}
			left = std::min(left, x);
			top = std::min(top, y);
			right = std::max(right, x);
			bottom = std::max(bottom, y);
		}
	}
	if (right >= left && bottom >= top) {
		visible = QRect(QPoint(left, top), QPoint(right, bottom));
	}
	const auto fitted = QSizeF(visible.size()).scaled(box.size(), Qt::KeepAspectRatio);
	const auto destination = QRectF(box.center() - QPointF(
		fitted.width() / 2., fitted.height() / 2.), fitted);
	painter.save();
	painter.setRenderHint(QPainter::SmoothPixmapTransform);
	painter.drawImage(destination, image, QRectF(visible));
	painter.restore();
	return true;
}

void ClearCache() {
	const auto lock = QMutexLocker(&CacheMutex);
	ImageCache.clear();
	ActiveResourceFiles.clear();
	RegistryReady = false;
	++CacheGeneration;
}

rpl::producer<> Changes() {
	return PackChanges.events();
}

} // namespace Extera::IconPacks

