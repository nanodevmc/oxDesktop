#pragma once

#include <QtCore/QString>
#include <vector>

namespace Extera::Update {

[[nodiscard]] std::vector<int> ParseVersion(QString version);

} // namespace Extera::Update
