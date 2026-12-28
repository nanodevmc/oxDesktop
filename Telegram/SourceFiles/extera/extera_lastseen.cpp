#include "extera/extera_lastseen.h"
#include "extera/extera_lastseen_data.h"

#include "oxdesk/oxdesk_config.h"

#include "base/timer.h"
#include "storage/storage_account.h"

#include <QtCore/QDir>
#include <QtCore/QFile>
#include <QtCore/QFileInfo>
#include <QtCore/QHash>
#include <QtCore/QMap>
#include <QtCore/QJsonDocument>
#include <QtCore/QJsonObject>
#include <QtCore/QSaveFile>

#include <algorithm>
#include <utility>
#include <vector>

namespace Extera::Lastseen {
namespace {

constexpr auto kSaveDelay = crl::time(3000);

class Store final {
public:
	explicit Store(Storage::Account &account);

	void observe(quint64 peerId, int timestamp);
	[[nodiscard]] int observed(quint64 peerId) const;
	void saveNow();

private:
	void load();
	void scheduleSave();

	Storage::Account &_account;
	QString _path;
	bool _writable = true;
	QMap<quint64, int> _values;
	base::Timer _saveTimer;
	bool _loaded = false;

};

Store::Store(Storage::Account &account)
: _account(account)
, _path(QDir(account.accountPath()).filePath(u"extera_lastseen.json"_q))
, _saveTimer([=] { saveNow(); }) {
}

void Store::load() {
	if (_loaded || _path.isEmpty()) {
		return;
	}
	_loaded = true;
	const auto bytes = _account.readExteraPrivateMigrating(
		Storage::ExteraPrivateRecord::Lastseen,
		_path,
		&_writable);
	_values = ReadLastseenValues(bytes);
}

void Store::scheduleSave() {
	_saveTimer.callOnce(kSaveDelay);
}

void Store::observe(quint64 peerId, int timestamp) {
	if (!peerId || timestamp <= 0) {
		return;
	}
	load();
	if (!ObserveLastseen(_values, peerId, timestamp)) {
		return;
	}
	scheduleSave();
}

int Store::observed(quint64 peerId) const {
	if (!_loaded) {
		const_cast<Store*>(this)->load();
	}
	const auto i = _values.constFind(peerId);
	return (i != _values.constEnd()) ? i.value() : 0;
}

void Store::saveNow() {
	if (!_loaded || _path.isEmpty()) {
		return;
	}
	if (_writable) {
		const auto bytes = WriteLastseenValues(_values);
		_writable = _account.writeExteraPrivate(
			Storage::ExteraPrivateRecord::Lastseen,
			bytes);
	}
}

QHash<Storage::Account*, Store*> &Stores() {
	static auto result = QHash<Storage::Account*, Store*>();
	return result;
}

Store *Find(Storage::Account &account) {
	auto &stores = Stores();
	const auto i = stores.find(&account);
	if (i != stores.end()) {
		return i.value();
	}
	const auto store = new Store(account);
	stores.insert(&account, store);
	return store;
}

} // namespace

bool Enabled() {
	return Extera::Bool(u"lastseen_local"_q, true);
}

void SetEnabled(bool value) {
	Extera::Config::Instance().setBool(u"lastseen_local"_q, value);
}

void Observe(Storage::Account &account, quint64 peerId, int timestamp) {
	Find(account)->observe(peerId, timestamp);
}

int Observed(Storage::Account &account, quint64 peerId) {
	return Find(account)->observed(peerId);
}

void Save(Storage::Account &account) {
	auto &stores = Stores();
	const auto i = stores.find(&account);
	if (i != stores.end()) {
		i.value()->saveNow();
		delete i.value();
		stores.erase(i);
	}
}

} // namespace Extera::Lastseen
