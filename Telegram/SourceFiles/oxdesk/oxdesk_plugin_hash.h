#pragma once

#include <QtCore/QString>

namespace Extera::PluginTrust {

[[nodiscard]] QString Sha256(const QString &path);

} // namespace Extera::PluginTrust
