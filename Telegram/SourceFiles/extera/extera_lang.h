#pragma once

#include <QtCore/QByteArray>
#include <QtCore/QString>
#include <string_view>

namespace Extera {

void ApplyRussian(const Fn<void(const QByteArray&, const QByteArray&)>& apply);
[[nodiscard]] QString LookupRussian(std::string_view key);
[[nodiscard]] QString LookupCustom(const QString &twoLetterCode, std::string_view key);

} // namespace Extera
