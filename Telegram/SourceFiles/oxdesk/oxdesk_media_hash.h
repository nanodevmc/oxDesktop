#pragma once

#include <QtCore/QString>

namespace Extera::MediaCache {

[[nodiscard]] QString ComputeFileHash(const QString &filePath);

} // namespace Extera::MediaCache
