#pragma once

#include <QtCore/QByteArray>
#include <QtCore/QMap>

namespace Extera::Lastseen {

inline constexpr auto kMaxLastseenEntries = 5000;

[[nodiscard]] QMap<quint64, int> ReadLastseenValues(const QByteArray &bytes);
[[nodiscard]] QByteArray WriteLastseenValues(const QMap<quint64, int> &values);
[[nodiscard]] bool ObserveLastseen(QMap<quint64, int> &values, quint64 peerId, int timestamp);

} // namespace Extera::Lastseen
