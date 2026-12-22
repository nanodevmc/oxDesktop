#include "extera/extera_lastseen_data.h"

#include <QtCore/QJsonDocument>
#include <QtCore/QJsonObject>

#include <algorithm>
#include <utility>
#include <vector>

namespace Extera::Lastseen {

QMap<quint64, int> ReadLastseenValues(const QByteArray &bytes) {
    auto result = QMap<quint64, int>();
    const auto document = QJsonDocument::fromJson(bytes);
    if (!document.isObject()) {
        return result;
    }
    const auto object = document.object();
    for (auto i = object.constBegin(); i != object.constEnd(); ++i) {
        auto ok = false;
        const auto peerId = i.key().toULongLong(&ok);
        const auto timestamp = i.value().toInt();
        if (ok && timestamp > 0) {
            result.insert(peerId, timestamp);
        }
    }
    return result;
}

QByteArray WriteLastseenValues(const QMap<quint64, int> &values) {
    auto object = QJsonObject();
    for (auto i = values.constBegin(); i != values.constEnd(); ++i) {
        object.insert(QString::number(i.key()), i.value());
    }
    return QJsonDocument(object).toJson(QJsonDocument::Compact);
}

bool ObserveLastseen(QMap<quint64, int> &values, quint64 peerId, int timestamp) {
    if (!peerId || timestamp <= 0) {
        return false;
    }
    const auto i = values.constFind(peerId);
    if (i != values.constEnd() && *i >= timestamp) {
        return false;
    }
    values.insert(peerId, timestamp);
    if (values.size() > kMaxLastseenEntries) {
        auto items = std::vector<std::pair<quint64, int>>();
        items.reserve(values.size());
        for (auto entry = values.constBegin(); entry != values.constEnd(); ++entry) {
            items.emplace_back(entry.key(), entry.value());
        }
        std::sort(items.begin(), items.end(), [](const auto &a, const auto &b) {
            return a.second > b.second;
        });
        items.resize(kMaxLastseenEntries);
        values.clear();
        for (const auto &item : items) {
            values.insert(item.first, item.second);
        }
    }
    return true;
}

} // namespace Extera::Lastseen
