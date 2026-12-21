#include "oxdesk/oxdesk_icon_pack_validation.h"
#include "oxdesk/oxdesk_update_version.h"
#include "oxdesk/oxdesk_lyrics_parser.h"

#include <QtCore/QJsonArray>
#include <QtCore/QJsonDocument>

#include <cstddef>
#include <cstdint>

extern "C" int LLVMFuzzerTestOneInput(const uint8_t *data, size_t size) {
    if (size > 65536) {
        return 0;
    }
    const auto bytes = QByteArray(reinterpret_cast<const char*>(data), qsizetype(size));
    const auto text = QString::fromUtf8(bytes);
    using namespace Extera::IconPacks::Validation;
    const auto stripped = WithoutJsonComments(bytes);
    const auto unique = HasUniqueJsonObjectKeys(stripped);
    const auto encoded = QJsonDocument(QJsonArray{ text }).toJson(QJsonDocument::Compact);
    const auto key = encoded.mid(1, encoded.size() - 2);
    const auto duplicate = QByteArray("{") + key + ":null," + key + ":null}";
    if (HasUniqueJsonObjectKeys(duplicate)) {
        __builtin_trap();
    }
    if (!unique && stripped.isEmpty()) {
        __builtin_trap();
    }
    const auto validPath = SafeRelativePath(text);
    if (validPath && (text.startsWith(u'/') || text.contains(u'\\')
            || text.split(u'/').contains(QStringLiteral("..")))) {
        __builtin_trap();
    }
    if (ValidResourceName(text) && text.size() > 128) {
        __builtin_trap();
    }
    const auto normalized = NormalizeSvg(bytes);
    if (normalized.size() > bytes.size() * 3) {
        __builtin_trap();
    }
    const auto safe = SafeSvg(bytes);
    if (safe && bytes.contains("<script>")) {
        __builtin_trap();
    }
    const auto lines = Extera::Lyrics::ParseLrc(text);
    for (const auto &line : lines) {
        if (line.timestampMs < 0 || line.timestampMs > 6039000) {
            __builtin_trap();
        }
    }
    const auto version = Extera::Update::ParseVersion(text);
    if (version.size() < 4) {
        __builtin_trap();
    }
    return 0;
}
