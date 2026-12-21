#include "oxdesk/oxdesk_media_hash.h"

#include <QtCore/QCryptographicHash>
#include <QtCore/QFile>
#include <algorithm>

namespace Extera::MediaCache {

QString ComputeFileHash(const QString &filePath) {
	QFile file(filePath);
	if (!file.open(QIODevice::ReadOnly)) {
		return QString();
	}

	QCryptographicHash hash(QCryptographicHash::Sha256);
	constexpr qint64 kChunkSize = qint64(512) * 1024;
	// Fast sampling: first 2MB, middle 512KB, last 512KB + file size
	const auto size = file.size();
	if (size <= qint64(4) * 1024 * 1024) {
		if (hash.addData(&file)) {
			return QString::fromLatin1(hash.result().toHex()) + '_' + QString::number(size);
		}
	} else {
		QByteArray buf = file.read(qint64(2) * 1024 * 1024);
		hash.addData(buf);
		file.seek(size / 2);
		hash.addData(file.read(kChunkSize));
		file.seek(std::max<qint64>(0, size - kChunkSize));
		hash.addData(file.read(kChunkSize));
		return QString::fromLatin1(hash.result().toHex()) + '_' + QString::number(size);
	}
	return QString();
}

} // namespace Extera::MediaCache
