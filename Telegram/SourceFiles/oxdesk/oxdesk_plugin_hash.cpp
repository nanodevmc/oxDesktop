#include "oxdesk/oxdesk_plugin_hash.h"

#include <QtCore/QCryptographicHash>
#include <QtCore/QFile>

namespace Extera::PluginTrust {

QString Sha256(const QString &path) {
	auto file = QFile(path);
	if (!file.open(QIODevice::ReadOnly)) {
		return QString();
	}
	auto hash = QCryptographicHash(QCryptographicHash::Sha256);
	hash.addData(&file);
	return QString::fromLatin1(hash.result().toHex());
}

} // namespace Extera::PluginTrust
