#include "oxdesk/oxdesk_lyrics_parser.h"

#include <QtCore/QRegularExpression>
#include <algorithm>

namespace Extera::Lyrics {

std::vector<Line> ParseLrc(const QString &lrc) {
	static const auto timestamp = QRegularExpression(
		QStringLiteral("\\[(\\d{1,3}):(\\d{2})(?:[.:](\\d{1,3}))?\\]"));
	auto result = std::vector<Line>();
	for (const auto &raw : lrc.split('\n')) {
		const auto line = raw.trimmed();
		auto offset = qsizetype(0);
		auto times = std::vector<int>();
		while (offset < line.size()) {
			const auto match = timestamp.match(line, offset,
				QRegularExpression::NormalMatch,
				QRegularExpression::AnchorAtOffsetMatchOption);
			if (!match.hasMatch()) {
				break;
			}
			auto fraction = match.captured(3);
			while (fraction.size() < 3) {
				fraction += '0';
			}
			times.push_back((match.captured(1).toInt() * 60
				+ match.captured(2).toInt()) * 1000 + fraction.toInt());
			offset = match.capturedEnd();
		}
		const auto text = line.mid(offset).trimmed();
		for (const auto time : times) {
			result.push_back({ .timestampMs = time, .text = text });
		}
	}
	std::stable_sort(result.begin(), result.end(), [](const Line &a, const Line &b) {
		return a.timestampMs < b.timestampMs;
	});
	return result;
}

} // namespace Extera::Lyrics
