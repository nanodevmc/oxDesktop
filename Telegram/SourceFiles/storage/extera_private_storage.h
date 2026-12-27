#pragma once

#include <QtCore/QByteArray>

namespace Storage {

struct ExteraPrivateValue {
	enum class State : unsigned char { Read, Absent, Broken };
	State state = State::Absent;
	QByteArray bytes;
};

enum class ExteraPrivateRecord : unsigned char { BotCache, BotChats, Lastseen };

} // namespace Storage
