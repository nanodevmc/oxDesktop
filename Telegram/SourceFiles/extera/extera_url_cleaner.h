#pragma once

#include <QtCore/QString>

namespace Extera {

[[nodiscard]] QString CleanUrl(const QString &urlString);
[[nodiscard]] QString CleanTextUrls(QString text);

} // namespace Extera
