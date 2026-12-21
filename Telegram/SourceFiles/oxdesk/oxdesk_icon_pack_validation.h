#pragma once

#include <QtCore/QByteArray>
#include <QtCore/QString>

namespace Extera::IconPacks::Validation {

[[nodiscard]] bool ValidResourceName(const QString &name);
[[nodiscard]] bool SafeRelativePath(const QString &path);
[[nodiscard]] QByteArray WithoutJsonComments(const QByteArray &bytes);
[[nodiscard]] bool HasUniqueJsonObjectKeys(const QByteArray &json);
[[nodiscard]] QByteArray NormalizeSvg(const QByteArray &bytes);
[[nodiscard]] bool SafeSvg(const QByteArray &svg);

} // namespace Extera::IconPacks::Validation
