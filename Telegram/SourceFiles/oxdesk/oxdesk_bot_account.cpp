#include "oxdesk/oxdesk_bot_account.h"

#include "api/api_updates.h"
#include "apiwrap.h"
#include "base/call_delayed.h"
#include "base/timer.h"
#include "data/data_channel.h"
#include "data/data_histories.h"
#include "data/data_peer.h"
#include "data/data_session.h"
#include "data/data_types.h"
#include "data/data_user.h"
#include "history/history.h"
#include "history/history_item.h"
#include "main/main_session.h"
#include "storage/storage_account.h"

#include <QtCore/QDataStream>
#include <QtCore/QFile>
#include <QtCore/QJsonArray>
#include <QtCore/QJsonDocument>
#include <QtCore/QJsonObject>
#include <QtCore/QSaveFile>
<<<<<<< HEAD
=======
#include <QtCore/QStringList>
>>>>>>> ac5ce4f1a79592bd201e41fcd8a496be2ec4c59d

namespace Extera::BotAccount {
namespace {

constexpr auto kSaveDelay = 2 * crl::time(1000);
constexpr auto kIdsPerRequest = 100;
constexpr auto kMaxRemembered = 5000;
constexpr auto kRecentPerChat = 1000;
constexpr auto kCachedPerChat = 300;
constexpr auto kMaxCachedTotal = 60000;
constexpr auto kHistoryLimit = 200;
constexpr auto kFewMessages = 40;
constexpr auto kDiscoverWindows = 20;
constexpr auto kHistoryScanWindows = 20;
constexpr auto kChannelRetryDelay = 5 * crl::time(60 * 1000);
constexpr auto kCacheMagic = quint32(0x0D8B0C01);
constexpr auto kCacheVersion = qint32(1);

template <typename T>
[[nodiscard]] QByteArray Serialize(const T &value) {
	auto buffer = mtpBuffer();
	value.write(buffer);
	return QByteArray(
		reinterpret_cast<const char*>(buffer.constData()),
		qsizetype(buffer.size()) * qsizetype(sizeof(mtpPrime)));
}

template <typename T>
[[nodiscard]] std::optional<T> Deserialize(const QByteArray &bytes) {
	if (bytes.isEmpty() || (bytes.size() % sizeof(mtpPrime))) {
		return std::nullopt;
	}
	auto from = reinterpret_cast<const mtpPrime*>(bytes.constData());
	const auto till = from + bytes.size() / sizeof(mtpPrime);
	auto result = T();
	if (!result.read(from, till)) {
		return std::nullopt;
	}
	return result;
}

[[nodiscard]] PeerId UserPeer(const MTPUser &data) {
	return data.match([](const auto &d) {
		return peerFromUser(UserId(d.vid().v));
	});
}

[[nodiscard]] bool IsMinUser(const MTPUser &data) {
	return data.match([](const MTPDuser &d) {
		return d.is_min();
	}, [](const auto &) {
		return false;
	});
}

[[nodiscard]] PeerId ChatPeer(const MTPChat &data) {
	return data.match([](const MTPDchatEmpty &d) {
		return peerFromChat(ChatId(d.vid().v));
	}, [](const MTPDchat &d) {
		return peerFromChat(ChatId(d.vid().v));
	}, [](const MTPDchatForbidden &d) {
		return peerFromChat(ChatId(d.vid().v));
	}, [](const auto &d) {
		return peerFromChannel(ChannelId(d.vid().v));
	});
}

[[nodiscard]] bool IsMinChat(const MTPChat &data) {
	return data.match([](const MTPDchannel &d) {
		return d.is_min();
	}, [](const auto &) {
		return false;
	});
}

[[nodiscard]] MTPDialog MakeDialog(PeerId peer, MsgId top) {
	return MTP_dialog(
		MTP_flags(0),
		peerToMTP(peer),
		MTP_int(int(top.bare)),
		MTP_int(int(top.bare)), // read_inbox_max_id
		MTP_int(int(top.bare)), // read_outbox_max_id
		MTP_int(0), // unread_count
		MTP_int(0), // unread_mentions_count
		MTP_int(0), // unread_reactions_count
		MTP_int(0), // unread_poll_votes_count
		MTP_peerNotifySettings(
			MTP_flags(0),
			MTPBool(),
			MTPBool(),
			MTPint(),
			MTPNotificationSound(),
			MTPNotificationSound(),
			MTPNotificationSound(),
			MTPBool(),
			MTPBool(),
			MTPNotificationSound(),
			MTPNotificationSound(),
			MTPNotificationSound()),
		MTPint(), // pts
		MTPDraftMessage(),
		MTPint(), // folder_id
		MTPint()); // ttl_period
}

struct Collected {
	bool failed = false;
	QVector<MTPMessage> messages;
	QVector<MTPUser> users;
	QVector<MTPChat> chats;
};

struct Entry {
	MsgId lastId = 0;
	uint64 accessHash = 0; // Channels only.
	std::vector<MsgId> recent; // Sorted, at most kRecentPerChat.
	base::flat_map<MsgId, QByteArray> messages; // At most kCachedPerChat.
};

class Tracker final {
public:
	explicit Tracker(not_null<Main::Session*> session);
	~Tracker();

	[[nodiscard]] const base::flat_map<PeerId, Entry> &chats() const {
		return _chats;
	}

	void storeMessage(const MTPMessage &data);
	void storeUser(const MTPUser &data);
	void storeChat(const MTPChat &data);
	void store(const Collected &data);
	void forget(PeerId peer, MsgId id);
	void forgetCommon(MsgId id);

	[[nodiscard]] Dialogs cachedDialogs(
		const std::vector<PeerId> &only = {}) const;
	[[nodiscard]] QVector<MTPMessage> cachedMessages(
		PeerId peer,
		int limit) const;
	[[nodiscard]] Collected peersFor(
		const QVector<MTPMessage> &messages) const;
	[[nodiscard]] std::vector<MsgId> knownIds(PeerId peer, int limit) const;
	[[nodiscard]] MsgId newestCommonId() const;
	[[nodiscard]] MsgId scanCursor() const {
		return _scanCursor;
	}
	void setScanCursor(MsgId id);
	[[nodiscard]] bool channelAvailable(PeerId peer, uint64 hash) const {
		const auto i = _channelFailures.find(peer);
		return hash && (i == end(_channelFailures)
			|| i->second.first != hash
			|| crl::now() >= i->second.second);
	}
	void channelFailed(PeerId peer, uint64 hash) {
		_channelFailures[peer] = { hash, crl::now() + kChannelRetryDelay };
	}

	template <typename Callback>
	void enumerateMessages(PeerId only, Callback &&callback) const {
		for (const auto &[peer, entry] : _chats) {
			if (only && peer != only) {
				continue;
			}
			for (const auto &[id, bytes] : entry.messages) {
				callback(peer, id, bytes);
			}
		}
	}

private:
	void remember(PeerId peer, MsgId id, uint64 accessHash);
	void loadIds();
	void loadCache();
	void save();
	void trim();

	const not_null<Main::Session*> _session;
	const QString _idsPath;
	const QString _cachePath;
	bool _idsWritable = true;
	bool _cacheWritable = true;
	base::flat_map<PeerId, Entry> _chats;
	base::flat_map<PeerId, std::pair<uint64, crl::time>> _channelFailures;
	base::flat_map<PeerId, QByteArray> _users;
	base::flat_map<PeerId, QByteArray> _chatsData;
	MsgId _scanCursor = 0;
	base::Timer _saveTimer;
	rpl::lifetime _lifetime;

};

base::flat_map<not_null<Main::Session*>, Tracker*> &Trackers() {
	static auto result = base::flat_map<not_null<Main::Session*>, Tracker*>();
	return result;
}

Tracker *Find(not_null<const Main::Session*> session) {
	const auto i = Trackers().find(const_cast<Main::Session*>(session.get()));
	return (i != end(Trackers())) ? i->second : nullptr;
}

Tracker::Tracker(not_null<Main::Session*> session)
: _session(session)
, _idsPath(session->local().basePath() + u"oxd_bot_chats.json"_q)
, _cachePath(session->local().basePath() + u"oxd_bot_cache.bin"_q)
, _saveTimer([=] { save(); }) {
	loadIds();
	loadCache();
	_session->data().newItemAdded(
	) | rpl::on_next([=](not_null<HistoryItem*> item) {
		const auto peer = item->history()->peer;
		const auto channel = peer->asChannel();
		remember(peer->id, item->id, channel ? channel->accessHash() : 0);
	}, _lifetime);
	_session->data().itemIdChanged(
	) | rpl::on_next([=](const Data::Session::IdChange &change) {
		remember(change.newId.peer, change.newId.msg, 0);
	}, _lifetime);
}

Tracker::~Tracker() {
	if (_saveTimer.isActive()) {
		save();
	}
}

void Tracker::loadIds() {
	const auto bytes = _session->local().readExteraPrivateMigrating(
		Storage::ExteraPrivateRecord::BotChats,
		_idsPath,
		&_idsWritable);
	const auto list = QJsonDocument::fromJson(bytes).array();
	for (const auto &value : list) {
		const auto object = value.toObject();
		const auto peer = DeserializePeerId(
			object.value(u"peer"_q).toString().toULongLong());
		const auto id = MsgId(object.value(u"msg"_q).toVariant().toLongLong());
		if (!peer || !IsServerMsgId(id)) {
			continue;
		}
		auto &entry = _chats[peer];
		entry.lastId = std::max(entry.lastId, id);
		if (const auto hash = object.value(u"hash"_q).toString().toULongLong()) {
			entry.accessHash = hash;
		}
		for (const auto &one : object.value(u"ids"_q).toArray()) {
			const auto value = MsgId(one.toVariant().toLongLong());
			if (IsServerMsgId(value)) {
				entry.recent.push_back(value);
			}
		}
		ranges::sort(entry.recent);
		entry.recent.erase(ranges::unique(entry.recent), end(entry.recent));
	}
}

void Tracker::loadCache() {
	const auto bytes = _session->local().readExteraPrivateMigrating(
		Storage::ExteraPrivateRecord::BotCache,
		_cachePath,
		&_cacheWritable);
	if (bytes.isEmpty()) {
		return;
	}
	auto stream = QDataStream(bytes);
	stream.setVersion(QDataStream::Qt_5_12);
	auto magic = quint32();
	auto version = qint32();
	stream >> magic >> version;
	if (magic != kCacheMagic || version != kCacheVersion) {
		return;
	}
	auto scan = qint64();
	auto users = quint32();
	stream >> scan >> users;
	_scanCursor = MsgId(scan);
	for (auto i = quint32(); i != users && stream.status() == QDataStream::Ok; ++i) {
		auto peer = quint64();
		auto bytes = QByteArray();
		stream >> peer >> bytes;
		_users[DeserializePeerId(peer)] = bytes;
	}
	auto chats = quint32();
	stream >> chats;
	for (auto i = quint32(); i != chats && stream.status() == QDataStream::Ok; ++i) {
		auto peer = quint64();
		auto bytes = QByteArray();
		stream >> peer >> bytes;
		_chatsData[DeserializePeerId(peer)] = bytes;
	}
	auto peers = quint32();
	stream >> peers;
	for (auto i = quint32(); i != peers && stream.status() == QDataStream::Ok; ++i) {
		auto peer = quint64();
		auto hash = quint64();
		auto count = quint32();
		stream >> peer >> hash >> count;
		const auto id = DeserializePeerId(peer);
		auto &entry = _chats[id];
		if (hash) {
			entry.accessHash = hash;
		}
		for (auto j = quint32(); j != count && stream.status() == QDataStream::Ok; ++j) {
			auto msg = qint64();
			auto bytes = QByteArray();
			stream >> msg >> bytes;
			const auto msgId = MsgId(msg);
			if (!IsServerMsgId(msgId)) {
				continue;
			}
			entry.messages[msgId] = bytes;
			entry.lastId = std::max(entry.lastId, msgId);
			const auto k = ranges::lower_bound(entry.recent, msgId);
			if (k == end(entry.recent) || *k != msgId) {
				entry.recent.insert(k, msgId);
			}
		}
	}
	if (stream.status() != QDataStream::Ok) {
		LOG(("Bot Account: cache file is damaged, it will be rewritten."));
	}
}

void Tracker::remember(PeerId peer, MsgId id, uint64 accessHash) {
	if (!peer || !IsServerMsgId(id) || peer == _session->userPeerId()) {
		return;
	}
	auto &entry = _chats[peer];
	const auto i = ranges::lower_bound(entry.recent, id);
	if (i == end(entry.recent) || *i != id) {
		entry.recent.insert(i, id);
		if (entry.recent.size() > kRecentPerChat) {
			entry.recent.erase(begin(entry.recent));
		}
	}
	entry.lastId = std::max(entry.lastId, id);
	if (accessHash) {
		entry.accessHash = accessHash;
	}
	if (_chats.size() > kMaxRemembered) {
		// Forget the chat that has been silent for the longest time.
		const auto oldest = ranges::min_element(
			_chats,
			std::less<>(),
			[](const auto &pair) { return pair.second.lastId.bare; });
		_chats.erase(oldest);
	}
	if (!_saveTimer.isActive()) {
		_saveTimer.callOnce(kSaveDelay);
	}
}

void Tracker::storeMessage(const MTPMessage &data) {
	if (data.type() == mtpc_messageEmpty) {
		return;
	}
	const auto peer = PeerFromMessage(data);
	const auto id = IdFromMessage(data);
	if (!peer || !IsServerMsgId(id)) {
		return;
	}
	remember(peer, id, 0);
	const auto i = _chats.find(peer);
	if (i == end(_chats)) {
		return;
	}
	auto &messages = i->second.messages;
	messages[id] = Serialize(data);
	while (messages.size() > kCachedPerChat) {
		messages.erase(begin(messages));
	}
	if (!_saveTimer.isActive()) {
		_saveTimer.callOnce(kSaveDelay);
	}
}

void Tracker::storeUser(const MTPUser &data) {
	if (IsMinUser(data)) {
		return;
	}
	if (const auto peer = UserPeer(data)) {
		_users[peer] = Serialize(data);
		if (!_saveTimer.isActive()) {
			_saveTimer.callOnce(kSaveDelay);
		}
	}
}

void Tracker::storeChat(const MTPChat &data) {
	if (IsMinChat(data)) {
		return;
	}
	if (const auto peer = ChatPeer(data)) {
		_chatsData[peer] = Serialize(data);
		if (!_saveTimer.isActive()) {
			_saveTimer.callOnce(kSaveDelay);
		}
	}
}

void Tracker::store(const Collected &data) {
	for (const auto &user : data.users) {
		storeUser(user);
	}
	for (const auto &chat : data.chats) {
		storeChat(chat);
	}
	for (const auto &message : data.messages) {
		storeMessage(message);
	}
}

void Tracker::forget(PeerId peer, MsgId id) {
	const auto i = _chats.find(peer);
	if (i == end(_chats)) {
		return;
	}
	auto &entry = i->second;
	entry.messages.remove(id);
	const auto j = ranges::lower_bound(entry.recent, id);
	if (j != end(entry.recent) && *j == id) {
		entry.recent.erase(j);
	}
	if (entry.lastId == id) {
		entry.lastId = entry.recent.empty() ? MsgId() : entry.recent.back();
	}
	if (!_saveTimer.isActive()) {
		_saveTimer.callOnce(kSaveDelay);
	}
}

void Tracker::forgetCommon(MsgId id) {
	// Ids of private chats and basic groups are unique per account.
	for (auto &[peer, entry] : _chats) {
		if (peer.is<ChannelId>()) {
			continue;
		}
		const auto j = ranges::lower_bound(entry.recent, id);
		if (j != end(entry.recent) && *j == id) {
			forget(peer, id);
			return;
		}
	}
}

MsgId Tracker::newestCommonId() const {
	auto result = MsgId();
	for (const auto &[peer, entry] : _chats) {
		if (!peer.is<ChannelId>()) {
			result = std::max(result, entry.lastId);
		}
	}
	return result;
}

void Tracker::setScanCursor(MsgId id) {
	if (_scanCursor != id) {
		_scanCursor = id;
		if (!_saveTimer.isActive()) {
			_saveTimer.callOnce(kSaveDelay);
		}
	}
}

std::vector<MsgId> Tracker::knownIds(PeerId peer, int limit) const {
	const auto i = _chats.find(peer);
	if (i == end(_chats)) {
		return {};
	}
	const auto &recent = i->second.recent;
	const auto from = std::max(0, int(recent.size()) - limit);
	return { begin(recent) + from, end(recent) };
}

QVector<MTPMessage> Tracker::cachedMessages(PeerId peer, int limit) const {
	auto result = QVector<MTPMessage>();
	const auto i = _chats.find(peer);
	if (i == end(_chats)) {
		return result;
	}
	const auto &messages = i->second.messages;
	for (auto j = messages.rbegin(); j != messages.rend(); ++j) {
		if (result.size() >= limit) {
			break;
		}
		if (const auto message = Deserialize<MTPMessage>(j->second)) {
			result.push_back(*message);
		}
	}
	return result; // Newest first, as history answers are.
}

Collected Tracker::peersFor(const QVector<MTPMessage> &messages) const {
	auto peers = base::flat_set<PeerId>();
	for (const auto &message : messages) {
		message.match([&](const MTPDmessageEmpty &) {
		}, [&](const auto &data) {
			peers.emplace(peerFromMTP(data.vpeer_id()));
			if (const auto from = data.vfrom_id()) {
				peers.emplace(peerFromMTP(*from));
			}
		});
	}
	auto result = Collected();
	for (const auto peer : peers) {
		if (peer.is<UserId>()) {
			const auto i = _users.find(peer);
			if (i != end(_users)) {
				if (const auto user = Deserialize<MTPUser>(i->second)) {
					result.users.push_back(*user);
				}
			}
		} else {
			const auto i = _chatsData.find(peer);
			if (i != end(_chatsData)) {
				if (const auto chat = Deserialize<MTPChat>(i->second)) {
					result.chats.push_back(*chat);
				}
			}
		}
	}
	return result;
}

Dialogs Tracker::cachedDialogs(const std::vector<PeerId> &only) const {
	auto result = Dialogs();
	for (const auto &[peer, entry] : _chats) {
		if ((!only.empty() && (ranges::find(only, peer) == end(only)))
			|| entry.messages.empty()) {
			continue;
		}
		const auto &[id, bytes] = entry.messages.back();
		if (const auto message = Deserialize<MTPMessage>(bytes)) {
			result.messages.push_back(*message);
			result.dialogs.push_back(MakeDialog(peer, id));
		}
	}
	auto peers = peersFor(result.messages);
	result.users = std::move(peers.users);
	result.chats = std::move(peers.chats);
	return result;
}

void Tracker::trim() {
	auto total = 0;
	for (const auto &[peer, entry] : _chats) {
		total += int(entry.messages.size());
	}
	while (total > kMaxCachedTotal) {
		auto oldest = end(_chats);
		for (auto i = begin(_chats); i != end(_chats); ++i) {
			if (!i->second.messages.empty()
				&& (oldest == end(_chats)
					|| i->second.lastId < oldest->second.lastId)) {
				oldest = i;
			}
		}
		if (oldest == end(_chats)) {
			break;
		}
		total -= int(oldest->second.messages.size());
		oldest->second.messages.clear();
	}
}

void Tracker::save() {
	trim();

	auto list = QJsonArray();
	for (const auto &[peer, entry] : _chats) {
		auto object = QJsonObject{
			{ u"peer"_q, QString::number(SerializePeerId(peer)) },
			{ u"msg"_q, QString::number(entry.lastId.bare) },
		};
		if (entry.accessHash) {
			object.insert(u"hash"_q, QString::number(entry.accessHash));
		}
		auto ids = QJsonArray();
		for (const auto id : entry.recent) {
			ids.push_back(double(id.bare));
		}
		object.insert(u"ids"_q, ids);
		list.push_back(object);
	}
	if (_idsWritable) {
		const auto ids = QJsonDocument(list).toJson(QJsonDocument::Compact);
		if (!_session->local().writeExteraPrivate(
				Storage::ExteraPrivateRecord::BotChats,
				ids)) {
			_idsWritable = false;
		}
	}
	auto cache = QByteArray();
	auto stream = QDataStream(&cache, QIODevice::WriteOnly);
	stream.setVersion(QDataStream::Qt_5_12);
	stream << kCacheMagic << kCacheVersion << qint64(_scanCursor.bare);
	stream << quint32(_users.size());
	for (const auto &[peer, bytes] : _users) {
		stream << quint64(SerializePeerId(peer)) << bytes;
	}
	stream << quint32(_chatsData.size());
	for (const auto &[peer, bytes] : _chatsData) {
		stream << quint64(SerializePeerId(peer)) << bytes;
	}
	stream << quint32(_chats.size());
	for (const auto &[peer, entry] : _chats) {
		stream
			<< quint64(SerializePeerId(peer))
			<< quint64(entry.accessHash)
			<< quint32(entry.messages.size());
		for (const auto &[id, bytes] : entry.messages) {
			stream << qint64(id.bare) << bytes;
		}
	}
	if (_cacheWritable && stream.status() == QDataStream::Ok
		&& !_session->local().writeExteraPrivate(
			Storage::ExteraPrivateRecord::BotCache,
			cache)) {
		_cacheWritable = false;
	}
}

void Append(Collected &to, const MTPmessages_Messages &result) {
	result.match([](const MTPDmessages_messagesNotModified &) {
	}, [&](const auto &data) {
		to.messages.append(data.vmessages().v);
		to.users.append(data.vusers().v);
		to.chats.append(data.vchats().v);
	});
}

// Asks the server for `ids` in chunks, stores the answers in the cache and
// drops the cached copies of ids the server reports as deleted.
mtpRequestId FetchIds(
		not_null<Main::Session*> session,
		ChannelData *channel,
		std::vector<MsgId> ids,
		Fn<void(Collected)> done) {
	struct State {
		Collected result;
		int pending = 0;
		Fn<void(Collected)> done;
	};
	const auto state = std::make_shared<State>();
	state->done = std::move(done);
	if (ids.empty()) {
		base::take(state->done)({});
		return 0;
	}
	const auto channelPeer = channel ? channel->id : PeerId();
	const auto channelHash = channel ? channel->accessHash() : 0;
	if (channel && (channel->isForbidden()
		|| !channelHash
		|| (Find(session) && !Find(session)->channelAvailable(
			channelPeer, channelHash)))) {
		base::take(state->done)({});
		return 0;
	}
	const auto finishOne = [=] {
		if (--state->pending == 0 && state->done) {
			base::take(state->done)(base::take(state->result));
		}
	};
	auto first = mtpRequestId(0);
	state->pending = (int(ids.size()) + kIdsPerRequest - 1) / kIdsPerRequest;
	for (auto from = 0; from < int(ids.size()); from += kIdsPerRequest) {
		auto chunk = QVector<MTPInputMessage>();
		auto requested = std::vector<MsgId>();
		for (auto i = from; i != std::min(int(ids.size()), from + kIdsPerRequest); ++i) {
			chunk.push_back(MTP_inputMessageID(MTP_int(int(ids[i].bare))));
			requested.push_back(ids[i]);
		}
		const auto handle = crl::guard(session, [=](
				const MTPmessages_Messages &result) {
			auto part = Collected();
			Append(part, result);
			if (const auto tracker = Find(session)) {
				tracker->store(part);
				auto returned = base::flat_set<MsgId>();
				for (const auto &message : part.messages) {
					if (message.type() != mtpc_messageEmpty) {
						returned.emplace(IdFromMessage(message));
					}
				}
				for (const auto id : requested) {
					if (!returned.contains(id)) {
						if (channelPeer) {
							tracker->forget(channelPeer, id);
						} else {
							tracker->forgetCommon(id);
						}
					}
				}
			}
			auto &to = state->result;
			for (const auto &message : part.messages) {
				if (message.type() != mtpc_messageEmpty) {
					to.messages.push_back(message);
				}
			}
			to.users.append(part.users);
			to.chats.append(part.chats);
			finishOne();
		});
		const auto failed = crl::guard(session, [=](const MTP::Error &error) {
			state->result.failed = true;
<<<<<<< HEAD
=======
			auto messageIds = QStringList();
			for (const auto id : requested) {
				messageIds.push_back(QString::number(id.bare));
			}
			if (channelPeer) {
				const auto channelId = peerToChannel(channelPeer).bare;
				const auto cause = (error.type() == u"CHANNEL_INVALID"_q)
					? u"Telegram rejected this channel_id. It is the numeric ID of the channel; the cached ID or its access reference may be stale, or this account may not be able to access the channel."_q
					: (error.type() == u"CHANNEL_PRIVATE"_q)
					? u"Telegram says this channel is private or unavailable to this account."_q
					: (error.type() == u"USER_NOT_PARTICIPANT"_q)
					? u"Telegram says the account is not a participant in this channel."_q
					: QString();
				LOG(("Bot account history request failed: operation channels.getMessages; parameter channel.channel_id=%1 (numeric Telegram channel ID); message_ids=[%2]; error=%3 (%4)%5").arg(
					QString::number(channelId),
					messageIds.join(u", "_q),
					error.type(),
					error.description(),
					cause.isEmpty()
						? QString()
						: QString(". Explanation: %1").arg(cause)));
			} else {
				LOG(("Bot account history request failed: operation messages.getMessages; message_ids=[%1]; error=%2 (%3)").arg(
					messageIds.join(u", "_q),
					error.type(),
					error.description()));
			}
>>>>>>> ac5ce4f1a79592bd201e41fcd8a496be2ec4c59d
			if (channelPeer && (error.type() == u"CHANNEL_INVALID"_q
				|| error.type() == u"CHANNEL_PRIVATE"_q
				|| error.type() == u"PEER_ID_INVALID"_q
				|| error.type() == u"USER_NOT_PARTICIPANT"_q)) {
				if (const auto tracker = Find(session)) {
					tracker->channelFailed(channelPeer, channelHash);
				}
			}
			finishOne();
		});
		const auto id = channel
			? session->api().request(MTPchannels_GetMessages(
				channel->inputChannel(),
				MTP_vector<MTPInputMessage>(std::move(chunk))
			)).done(handle).fail(failed).send()
			: session->api().request(MTPmessages_GetMessages(
				MTP_vector<MTPInputMessage>(std::move(chunk))
			)).done(handle).fail(failed).send();
		if (!first) {
			first = id;
		}
	}
	return first;
}

[[nodiscard]] MsgId ScanTop(
		not_null<Main::Session*> session,
		not_null<const Tracker*> tracker) {
	if (const auto cursor = tracker->scanCursor()) {
		return cursor;
	}
	return std::max(
		tracker->newestCommonId(),
		MsgId(session->updates().pts())) + 1;
}

// Walks the shared id sequence of private chats and basic groups down from
// the scan cursor, window by window, until `enough` says so or `windows`
// requests were made. Every found message lands in the cache.
void ApplyDialogs(not_null<Main::Session*> session, const Dialogs &dialogs);

mtpRequestId ScanCommonBox(
		not_null<Main::Session*> session,
		int windows,
		const Fn<bool()>& enough,
		const Fn<void()>& done) {
	const auto tracker = Find(session);
	if (!tracker) {
		done();
		return 0;
	}
	const auto top = ScanTop(session, tracker);
	if (top <= 1 || windows <= 0 || (enough && enough())) {
		done();
		return 0;
	}
	const auto till = std::max(MsgId(1), top - kIdsPerRequest);
	auto ids = std::vector<MsgId>();
	for (auto id = top - 1; id >= till; --id) {
		ids.push_back(id);
	}
	return FetchIds(session, nullptr, std::move(ids), crl::guard(session, [=](
			const Collected& collected) {
		if (const auto tracker = Find(session)) {
			if (collected.failed) {
				done();
				return;
			}
			tracker->setScanCursor(till);
			auto peers = std::vector<PeerId>();
			for (const auto &message : collected.messages) {
				const auto peer = PeerFromMessage(message);
				if (peer && !ranges::contains(peers, peer)) {
					peers.push_back(peer);
				}
			}
			if (!peers.empty()) {
				ApplyDialogs(session, tracker->cachedDialogs(peers));
			}
		}
		ScanCommonBox(session, windows - 1, enough, done);
	}));
}

void ApplyDialogs(not_null<Main::Session*> session, const Dialogs &dialogs) {
	if (dialogs.dialogs.isEmpty()) {
		return;
	}
	session->data().histories().applyPeerDialogs(MTP_messages_peerDialogs(
		MTP_flags(0),
		MTPVector<MTPForumTopic>(),
		MTP_vector<MTPDialog>(dialogs.dialogs),
		MTP_vector<MTPMessage>(dialogs.messages),
		MTP_vector<MTPChat>(dialogs.chats),
		MTP_vector<MTPUser>(dialogs.users),
		MTP_updates_state(
			MTP_int(0),
			MTP_int(0),
			MTP_int(0),
			MTP_int(0),
			MTP_int(0))));
	session->data().chatsListChanged(nullptr);
}

// Refreshes the newest message of every known chat and continues the scan
// for chats this session has not seen yet.
void RefreshDialogs(not_null<Main::Session*> session, Fn<void()> done) {
	const auto tracker = Find(session);
	if (!tracker) {
		done();
		return;
	}
	struct State {
		int pending = 0;
		Fn<void()> done;
	};
	const auto state = std::make_shared<State>();
	state->done = std::move(done);
	const auto finishOne = crl::guard(session, [=] {
		if (--state->pending == 0 && state->done) {
			base::take(state->done)();
		}
	});
	++state->pending;

	auto common = std::vector<MsgId>();
	for (const auto &[peer, entry] : tracker->chats()) {
		if (!entry.lastId) {
			continue;
		} else if (peer.is<ChannelId>()) {
			const auto channel = session->data().channelLoaded(
				peerToChannel(peer));
			if (channel || entry.accessHash) {
				const auto use = channel
					? channel
					: session->data().channel(peerToChannel(peer)).get();
				if (!channel && entry.accessHash) {
					use->setAccessHash(entry.accessHash);
				}
				++state->pending;
				FetchIds(session, use, { entry.lastId }, [=](const Collected&) {
					finishOne();
				});
			}
		} else {
			common.push_back(entry.lastId);
		}
	}
	++state->pending;
	FetchIds(session, nullptr, std::move(common), [=](const Collected&) {
		finishOne();
	});
	++state->pending;
	ScanCommonBox(session, kDiscoverWindows, nullptr, finishOne);
	finishOne();
}

} // namespace

bool Is(not_null<const Main::Session*> session) {
	return session->isBot();
}

void Track(not_null<Main::Session*> session) {
	if (!Is(session) || Find(session)) {
		return;
	}
	const auto tracker = session->lifetime().make_state<Tracker>(session);
	Trackers().emplace(session, tracker);
	session->lifetime().add([=] {
		Trackers().remove(session);
	});
	// The updates state (and with it the newest message id) arrives a bit
	// after the first chat list request on a fresh login.
	base::call_delayed(5 * crl::time(1000), session, [=] {
		const auto tracker = Find(session);
		if (!tracker) {
			return;
		}
		RefreshDialogs(session, crl::guard(session, [=] {
			if (const auto tracker = Find(session)) {
				ApplyDialogs(session, tracker->cachedDialogs());
			}
		}));
	});
}

void LoadDialogs(
		not_null<Main::Session*> session,
		const Fn<void(Dialogs)>& done) {
	Track(session);
	const auto tracker = Find(session);
	if (!tracker) {
		done({});
		return;
	}
	auto cached = tracker->cachedDialogs();
	done(std::move(cached));
}

void LoadDialogEntries(
		not_null<Main::Session*> session,
		const std::vector<PeerId>& peers,
		const Fn<void(const MTPmessages_PeerDialogs &)>& done) {
	Track(session);
	const auto deliver = [session, peers = peers, done = done] {
		const auto tracker = Find(session);
		const auto dialogs = tracker
			? tracker->cachedDialogs(peers)
			: Dialogs();
		done(MTP_messages_peerDialogs(
			MTP_flags(0),
			MTPVector<MTPForumTopic>(),
			MTP_vector<MTPDialog>(dialogs.dialogs),
			MTP_vector<MTPMessage>(dialogs.messages),
			MTP_vector<MTPChat>(dialogs.chats),
			MTP_vector<MTPUser>(dialogs.users),
			MTP_updates_state(
				MTP_int(0),
				MTP_int(0),
				MTP_int(0),
				MTP_int(0),
				MTP_int(0))));
	};
	const auto tracker = Find(session);
	if (!tracker) {
		deliver();
		return;
	}
	// The newest known message of each chat: usually it is already cached
	// from the update that brought the chat, otherwise ask for it.
	auto common = std::vector<MsgId>();
	auto channels = std::vector<std::pair<not_null<ChannelData*>, MsgId>>();
	for (const auto peer : peers) {
		const auto i = tracker->chats().find(peer);
		if (i == end(tracker->chats())
			|| !i->second.lastId
			|| i->second.messages.contains(i->second.lastId)) {
			continue;
		}
		if (peer.is<ChannelId>()) {
			if (const auto channel = session->data().channelLoaded(
					peerToChannel(peer))) {
				channels.emplace_back(channel, i->second.lastId);
			}
		} else {
			common.push_back(i->second.lastId);
		}
	}
	const auto pending = std::make_shared<int>(1 + int(channels.size()));
	const auto finishOne = crl::guard(session, [pending, deliver = deliver](const Collected&) {
		if (--*pending == 0) {
			deliver();
		}
	});
	FetchIds(session, nullptr, std::move(common), finishOne);
	for (const auto &[channel, id] : channels) {
		FetchIds(session, channel, { id }, finishOne);
	}
}

void RequestCachedHistory(
		not_null<PeerData*> peer,
		MsgId before,
		MsgId after,
		const Fn<void(const MTPmessages_Messages &)>& done) {
	const auto session = &peer->session();
	Track(session);
	const auto peerId = peer->id;
	base::call_delayed(0, session, [=] {
		const auto tracker = Find(session);
		auto messages = tracker
			? tracker->cachedMessages(peerId, kRecentPerChat)
			: QVector<MTPMessage>();
		messages.erase(ranges::remove_if(messages, [=](const MTPMessage &message) {
			const auto id = IdFromMessage(message);
			return (before && id >= before) || (after && id <= after);
		}), messages.end());
		const auto peers = tracker ? tracker->peersFor(messages) : Collected();
		done(MTP_messages_messages(
			MTP_vector<MTPMessage>(std::move(messages)),
			MTP_vector<MTPForumTopic>(),
			MTP_vector<MTPChat>(peers.chats),
			MTP_vector<MTPUser>(peers.users)));
	});
}

mtpRequestId RequestHistory(
		not_null<PeerData*> peer,
		const Fn<void(const MTPmessages_Messages &)>& done,
		const Fn<void(const MTP::Error &)>& fail) {
	const auto session = &peer->session();
	Track(session);
	const auto tracker = Find(session);
	if (!tracker) {
		base::call_delayed(0, session, [=] {
			fail(MTP::Error::Local(u"BOT_CACHE_GONE"_q, QString()));
		});
		return 0;
	}
	const auto peerId = peer->id;
	const auto deliver = crl::guard(session, [=] {
		base::call_delayed(0, session, [=] {
			const auto tracker = Find(session);
			if (!tracker) {
				fail(MTP::Error::Local(u"BOT_CACHE_GONE"_q, QString()));
				return;
			}
			auto messages = tracker->cachedMessages(peerId, kHistoryLimit);
			auto peers = tracker->peersFor(messages);
			done(MTP_messages_messages(
				MTP_vector<MTPMessage>(std::move(messages)),
				MTP_vector<MTPForumTopic>(),
				MTP_vector<MTPChat>(std::move(peers.chats)),
				MTP_vector<MTPUser>(std::move(peers.users))));
		});
	});

	if (const auto channel = peer->asChannel()) {
		// Channel ids are a dense sequence per channel: fill the gaps below
		// the known messages directly.
		auto ids = tracker->knownIds(peerId, kHistoryLimit);
		if (ids.empty()) {
			const auto i = tracker->chats().find(peerId);
			if (i == end(tracker->chats()) || !i->second.lastId) {
				deliver();
				return 0;
			}
			ids.push_back(i->second.lastId);
		}
		auto bottom = ids.front();
		while (int(ids.size()) < kHistoryLimit && bottom > 1) {
			bottom = bottom - 1;
			ids.insert(begin(ids), bottom);
		}
		return FetchIds(session, channel, std::move(ids), [=](const Collected&) {
			deliver();
		});
	}

	auto ids = tracker->knownIds(peerId, kHistoryLimit);
	const auto refresh = [=](std::vector<MsgId> ids) {
		return FetchIds(session, nullptr, std::move(ids), [=](const Collected&) {
			deliver();
		});
	};
	if (int(ids.size()) >= kFewMessages || ScanTop(session, tracker) <= 1) {
		if (ids.empty()) {
			deliver();
			return 0;
		}
		return refresh(std::move(ids));
	}
	// Few messages are known here: look further back in the shared id
	// sequence first. The scan also fills the cache of other chats.
	const auto enough = [=] {
		const auto tracker = Find(session);
		return !tracker
			|| int(tracker->knownIds(peerId, kFewMessages).size())
				>= kFewMessages;
	};
	// ScanTop() > 1 and enough() is false here, so the scan always sends
	// a request and `done` never runs synchronously.
	return ScanCommonBox(session, kHistoryScanWindows, enough, [=] {
		const auto tracker = Find(session);
		if (!tracker) {
			deliver();
			return;
		}
		refresh(tracker->knownIds(peerId, kHistoryLimit));
	});
}

std::vector<not_null<HistoryItem*>> Search(
		not_null<Main::Session*> session,
		const QString &query,
		PeerData *inPeer,
		int limit) {
	Track(session);
	const auto tracker = Find(session);
	const auto needle = query.trimmed();
	if (!tracker || needle.isEmpty()) {
		return {};
	}
	struct Found {
		TimeId date = 0;
		MTPMessage message;
	};
	auto found = std::vector<Found>();
	tracker->enumerateMessages(inPeer ? inPeer->id : PeerId(), [&](
			PeerId peer,
			MsgId id,
			const QByteArray &bytes) {
		const auto message = Deserialize<MTPMessage>(bytes);
		if (!message || message->type() != mtpc_message) {
			return;
		}
		const auto &data = message->c_message();
		if (!qs(data.vmessage()).contains(needle, Qt::CaseInsensitive)) {
			return;
		}
		found.push_back({ data.vdate().v, *message });
	});
	ranges::sort(found, std::greater<>(), &Found::date);
	if (int(found.size()) > limit) {
		found.resize(limit);
	}
	auto messages = QVector<MTPMessage>();
	for (const auto &one : found) {
		messages.push_back(one.message);
	}
	const auto peers = tracker->peersFor(messages);
	session->data().processUsers(MTP_vector<MTPUser>(peers.users));
	session->data().processChats(MTP_vector<MTPChat>(peers.chats));
	auto result = std::vector<not_null<HistoryItem*>>();
	for (const auto &message : messages) {
		if (!session->data().peerLoaded(PeerFromMessage(message))) {
			continue;
		}
		if (const auto item = session->data().addNewMessage(
				message,
				MessageFlags(),
				NewMessageType::Existing)) {
			result.push_back(item);
		}
	}
	return result;
}

void CacheMessage(not_null<Main::Session*> session, const MTPMessage &data) {
	if (const auto tracker = Find(session)) {
		tracker->storeMessage(data);
	}
}

void CacheUser(not_null<Main::Session*> session, const MTPUser &data) {
	if (const auto tracker = Find(session)) {
		tracker->storeUser(data);
	}
}

void CacheChat(not_null<Main::Session*> session, const MTPChat &data) {
	if (const auto tracker = Find(session)) {
		tracker->storeChat(data);
	}
}

} // namespace Extera::BotAccount
