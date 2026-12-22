#pragma once

#include "oxdesk/oxdesk_companion_rules.h"

#include <QtCore/QByteArray>
#include <QtCore/QtGlobal>

namespace Extera {

inline constexpr auto kMaxProfileBytes = 8192;

[[nodiscard]] bool ReadAppearance(
    const QByteArray &bytes, quint64 id, BadgeKind kind, CompanionAppearance &result);
[[nodiscard]] QByteArray GitBlobHash(const QByteArray &bytes);
[[nodiscard]] bool ValidCompanionFile(const QByteArray &bytes, quint64 id);

} // namespace Extera
