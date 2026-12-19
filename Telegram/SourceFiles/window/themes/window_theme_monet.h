/*
oxDesktop: Monet colours. Licensed under GPLv3, like the rest of the project.
*/
#pragma once

#include <QtCore/QString>
#include <QtGui/QColor>

#include <optional>

namespace Window::Theme {

void StartMonet();
[[nodiscard]] std::optional<QColor> MonetImageSeed(const QString &path);

} // namespace Window::Theme
