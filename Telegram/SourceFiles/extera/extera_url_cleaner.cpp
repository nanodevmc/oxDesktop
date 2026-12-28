#include "extera/extera_url_cleaner.h"

#include <QtCore/QRegularExpression>
#include <QtCore/QUrl>
#include <QtCore/QUrlQuery>

namespace Extera {

QString CleanUrl(const QString &urlString) {
	const auto url = QUrl(urlString);
	if (!url.isValid() || !url.hasQuery()) {
		return urlString;
	}
	const auto query = QUrlQuery(url);
	const auto items = query.queryItems();
	auto cleaned = QUrlQuery();
	auto removed = false;
	for (const auto &[key, val] : items) {
		const auto lower = key.toLower();
		if (lower.startsWith(QStringLiteral("utm_"))
			|| lower == QStringLiteral("si")
			|| lower == QStringLiteral("igshid")
			|| lower == QStringLiteral("fbclid")
			|| lower == QStringLiteral("gclid")
			|| lower == QStringLiteral("ref")
			|| lower == QStringLiteral("mc_cid")
			|| lower == QStringLiteral("mc_eid")) {
			removed = true;
			continue;
		}
		cleaned.addQueryItem(key, val);
	}
	if (!removed) {
		return urlString;
	}
	auto result = url;
	if (cleaned.isEmpty()) {
		result.setQuery(QString());
	} else {
		result.setQuery(cleaned);
	}
	return result.toString(QUrl::FullyEncoded);
}

QString CleanTextUrls(QString text) {
	static const auto urlRe = QRegularExpression(
		QStringLiteral("https?://[^\\s]+"),
		QRegularExpression::CaseInsensitiveOption);
	auto i = urlRe.globalMatch(text);
	auto offset = qsizetype(0);
	while (i.hasNext()) {
		const auto match = i.next();
		auto original = match.captured(0);
		while (!original.isEmpty()) {
			const auto last = original.back();
			const auto closing = (last == ')' && original.count(')') > original.count('('))
				|| (last == ']' && original.count(']') > original.count('['))
				|| (last == '}' && original.count('}') > original.count('{'));
			if (!closing && !QStringLiteral(".,!?;:\"'").contains(last)) {
				break;
			}
			original.chop(1);
		}
		const auto cleaned = CleanUrl(original);
		if (cleaned != original) {
			text.replace(match.capturedStart(0) + offset, original.size(), cleaned);
			offset += cleaned.size() - original.size();
		}
	}
	return text;
}

} // namespace Extera
