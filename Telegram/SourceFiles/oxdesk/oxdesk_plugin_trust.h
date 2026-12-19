#pragma once

#include <QtCore/QString>
#include <rpl/rpl.h>

#include <vector>

class PeerData;

namespace Main {
class Session;
} // namespace Main

namespace Extera::PluginTrust {

struct Source {
	uint64 id = 0;
	QString username;
};

[[nodiscard]] std::vector<Source> Sources();
[[nodiscard]] rpl::producer<bool> SourcesChanges();
[[nodiscard]] QString VerifiedCatalogInvite();
void RefreshCatalogSources(not_null<Main::Session*> session);
[[nodiscard]] std::vector<uint64> TrustedChannels();
void SetCatalogTrustedChannels(const std::vector<uint64> &channels);
[[nodiscard]] DocumentId TrustedEmoji();
[[nodiscard]] bool IsTrustedChannel(not_null<PeerData*> peer);
[[nodiscard]] QString Sha256(const QString &path);
void Verify(
	not_null<Main::Session*> session,
	const QString &path,
	Fn<void(bool)> done);

} // namespace Extera::PluginTrust
