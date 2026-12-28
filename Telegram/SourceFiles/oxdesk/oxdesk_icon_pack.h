#pragma once

#include "oxdesk/oxdesk_icon_pack_metadata.h"

#include <QtCore/QStringList>
#include <QtCore/QByteArray>
#include <QtGui/QImage>

#include <rpl/rpl.h>

#include <vector>

class QPainter;
class QRectF;

namespace Extera::IconPacks {

inline constexpr auto kMaxArchiveBytes = 64LL * 1024 * 1024;

struct OperationResult {
	PackInfo pack;
	QString error;

	[[nodiscard]] explicit operator bool() const {
		return error.isEmpty();
	}
};

// Reads pack metadata and archive structure for the install confirmation.
// Install performs SVG safety validation before publishing any pack files.
[[nodiscard]] OperationResult Inspect(const QString &archivePath);
[[nodiscard]] OperationResult Inspect(const QByteArray &archive);

// Installs the archive into the application's private data directory.
// Existing packs with the same id are replaced atomically when possible.
[[nodiscard]] OperationResult Install(const QString &archivePath);
[[nodiscard]] OperationResult Install(const QByteArray &archive);

[[nodiscard]] std::vector<PackInfo> Installed();
[[nodiscard]] QStringList ActivePacks();
[[nodiscard]] bool SetActivePacks(const QStringList& ids);
[[nodiscard]] bool SetPackActive(const QString &id, bool active);
[[nodiscard]] bool Remove(const QString &id);

// Resolves an icon by ExteraGram Android drawable resource name. A null image
// means the active packs do not provide the requested resource.
[[nodiscard]] QImage Resolve(
	const QString &resourceName,
	QSize targetSize = QSize());

// Paints an override into target and reports whether an override was found.
[[nodiscard]] bool Paint(
	QPainter &painter,
	const QString &resourceName,
	const QRectF &target);

void ClearCache();
[[nodiscard]] rpl::producer<> Changes();

} // namespace Extera::IconPacks
