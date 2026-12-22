#pragma once

#include <QtCore/QString>

#include <optional>

namespace Extera {

[[nodiscard]] std::optional<double> ParseMathExpression(const QString &text);

} // namespace Extera
