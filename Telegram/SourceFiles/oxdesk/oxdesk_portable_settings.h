#pragma once

#include <QtCore/QByteArray>
#include <QtCore/QJsonObject>

namespace Extera {

inline constexpr auto kMaxPortableSettingsBytes = 1024 * 1024;

[[nodiscard]] QJsonObject SelectPortableSettings(const QJsonObject &values);
[[nodiscard]] QJsonObject ReadPortableSettings(const QByteArray &data);

} // namespace Extera
