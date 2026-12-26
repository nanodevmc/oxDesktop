#pragma once

#include "oxdesk/oxdesk_badge_kind.h"

#include <QtCore/QDate>

class PeerData;

namespace Extera {


struct TrustedSource {
	uint64 id = 0;
	QString username;
};

struct NowPlayingInfo {
	bool playing = false;
	QString title;
	QString artist;
};

void StartBadges();
void RefreshBadgeRegistry();

[[nodiscard]] BadgeKind BadgeKindFor(not_null<PeerData*> peer);
[[nodiscard]] bool BadgeApiError(not_null<PeerData*> peer);
[[nodiscard]] bool IsOxDesktopBadge(not_null<PeerData*> peer);
[[nodiscard]] DocumentId BadgeEmoji(not_null<PeerData*> peer);
[[nodiscard]] bool BadgeHasCustomEmoji(not_null<PeerData*> peer);
[[nodiscard]] QString BadgeCustomText(not_null<PeerData*> peer);
[[nodiscard]] int BadgeNumber(not_null<PeerData*> peer);
[[nodiscard]] QDate BadgeRegistrationDate(not_null<PeerData*> peer);
[[nodiscard]] DocumentId BadgeTypeEmoji(const QString &type);
[[nodiscard]] std::optional<std::vector<TrustedSource>> TrustedSources();
[[nodiscard]] bool IsTrustedHash(const QString &sha256);
void RequestNowPlaying(
	not_null<PeerData*> peer,
	Fn<void(NowPlayingInfo)> done);

} // namespace Extera
