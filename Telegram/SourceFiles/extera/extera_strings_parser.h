#pragma once

#include <QtCore/QByteArray>

#include <utility>
#include <vector>

namespace Extera {

using StringPair = std::pair<QByteArray, QByteArray>;

[[nodiscard]] std::vector<StringPair> ParseStringsContent(const QByteArray &content);

} // namespace Extera
