#pragma once

#include <QtCore/QJsonValue>
#include <QtCore/QMetaType>
#include <QtCore/QVariant>

namespace Extera::Plugins {

[[nodiscard]] bool QtJsonType(QMetaType type);
[[nodiscard]] QVariant QtArgument(const QJsonValue &value, QMetaType type);

} // namespace Extera::Plugins
