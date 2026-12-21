#include "oxdesk/oxdesk_lyrics_parser.h"

#include <QtCore/QRegularExpression>
#include <QtCore/QStringList>

namespace Extera::Lyrics {

std::vector<Line> ParseLrc(const QString &lrc) {
	static const auto kLineRe = QRegularExpression(
		QStringLiteral("^\\[(\\d{1,2}):(\\d{2})(?:[.:](\\d{2,3}))?\\](.*)$"));
	auto result = std::vector<Line>();
	for (const auto &rawLine : lrc.split('\n')) {
		const auto trimmed = rawLine.trimmed();
		const auto m = kLineRe.match(trimmed);
		if (!m.hasMatch()) {
			continue;
		}
		const auto min = m.captured(1).toInt();
		const auto sec = m.captured(2).toInt();
		auto frac = m.captured(3);
		if (frac.size() == 2) {
			frac.append('0');
		}
		const auto ms = frac.toInt();
		const auto text = m.captured(4).trimmed();
		result.push_back({
			.timestampMs = (min * 60 + sec) * 1000 + ms,
			.text = text,
		});
	}
	return result;
}

} // namespace Extera::Lyrics
