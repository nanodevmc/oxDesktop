#pragma once

#include <QtCore/QString>
#include <vector>

namespace Extera::Lyrics {

struct Line {
	int timestampMs = 0;
	QString text;
};

[[nodiscard]] std::vector<Line> ParseLrc(const QString &lrc);

} // namespace Extera::Lyrics
