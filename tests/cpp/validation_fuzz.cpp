#include "extera/extera_lastseen_data.h"
#include "extera/extera_math_parser.h"
#include "extera/extera_strings_parser.h"
#include "extera/extera_url_cleaner.h"
#include "oxdesk/oxdesk_changelog_parser.h"
#include "oxdesk/oxdesk_companion_profile.h"
#include "oxdesk/oxdesk_icon_pack_metadata.h"
#include "oxdesk/oxdesk_portable_settings.h"
#include "oxdesk/oxdesk_icon_pack_validation.h"
#include "oxdesk/oxdesk_update_version.h"
#include "oxdesk/oxdesk_lyrics_parser.h"

#include <QtCore/QJsonArray>
#include <QtCore/QJsonDocument>

#include <cmath>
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
    auto pack = Extera::IconPacks::ParsedPack();
    auto error = QString();
    if (Extera::IconPacks::ParseMetadata(bytes, &pack, &error)) {
        if (!Extera::IconPacks::ValidPackId(pack.info.id)
            || pack.info.name.isEmpty() || pack.icons.isEmpty()
            || pack.info.resources != pack.icons.keys()) {
            __builtin_trap();
        }
        for (auto i = pack.icons.cbegin(); i != pack.icons.cend(); ++i) {
            if (!ValidResourceName(i.key()) || !SafeRelativePath(i.value())
                || !Extera::IconPacks::SupportedImagePath(i.value())) {
                __builtin_trap();
            }
        }
    }
    const auto settings = Extera::ReadPortableSettings(bytes);
    if (Extera::SelectPortableSettings(settings) != settings) {
        __builtin_trap();
    }
    const auto strings = Extera::ParseStringsContent(bytes);
    if (strings.size() > size) {
        __builtin_trap();
    }
    auto appearance = Extera::CompanionAppearance();
    if (Extera::ReadAppearance(bytes, 42, Extera::BadgeKind::Owner, appearance)
        && !Extera::CompanionAllowed(Extera::BadgeKind::Owner, appearance)) {
        __builtin_trap();
    }
    const auto releases = Extera::Changelog::ParseReleases(
        text, { .fallbackVersion = QStringLiteral("test") });
    for (const auto &release : releases) {
        if (release.version.isEmpty()) {
            __builtin_trap();
        }
    }
    const auto lastseen = Extera::Lastseen::ReadLastseenValues(bytes);
    if (Extera::Lastseen::ReadLastseenValues(
            Extera::Lastseen::WriteLastseenValues(lastseen)) != lastseen) {
        __builtin_trap();
    }
    const auto math = Extera::ParseMathExpression(text);
    if (math && !std::isfinite(*math)) {
        __builtin_trap();
    }
    const auto cleaned = Extera::CleanUrl(text);
    if (Extera::CleanUrl(cleaned) != cleaned) {
        __builtin_trap();
    }
    const auto version = Extera::Update::ParseVersion(text);
    if (version.size() < 4) {
        __builtin_trap();
    }
    return 0;
}
