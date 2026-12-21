#pragma once

#include "oxdesk/oxdesk_lyrics_parser.h"

#include <QtCore/QString>
#include <vector>

namespace Window {
class SessionController;
} // namespace Window

namespace Extera::Lyrics {

struct Result {
	bool synced = false;
	std::vector<Line> lines;
	QString plain;
};

void Fetch(
	const QString &artist,
	const QString &title,
	int durationSec,
	const Fn<void(Result)>& callback);

void ShowBox(
	not_null<Window::SessionController*> controller,
	const QString &artist,
	const QString &title,
	int durationSec);

} // namespace Extera::Lyrics
