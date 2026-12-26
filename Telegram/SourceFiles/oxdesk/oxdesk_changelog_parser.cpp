#include "oxdesk/oxdesk_changelog_parser.h"

namespace Extera::Changelog {

[[nodiscard]] std::vector<StructuredRelease> ParseReleases(
		const QString &text,
		const ParseOptions &options) {
	auto result = std::vector<StructuredRelease>();
	auto normalized = text;
	normalized.remove('\r');
	const auto lines = normalized.split('\n');

	auto currentRelease = (StructuredRelease*)nullptr;
	auto currentLang = (LanguageBlock*)nullptr;
	auto currentSub = (SubBlock*)nullptr;

	auto ensureRelease = [&](const QString &ver, const QString &dateStr) -> StructuredRelease & {
		result.push_back({
			.version = ver,
			.date = QDate::fromString(dateStr,
				(dateStr.size() == 10) ? QStringLiteral("dd.MM.yyyy") : QStringLiteral("dd.MM.yy")),
			.rawBody = QString(),
			.languages = {},
		});
		currentRelease = &result.back();
		currentLang = nullptr;
		currentSub = nullptr;
		return result.back();
	};

	auto ensureLang = [&](const QString &code, const QString &title) -> LanguageBlock & {
		auto &release = currentRelease
			? *currentRelease
			: ensureRelease(options.fallbackVersion, QString());
		for (auto &language : release.languages) {
			if (language.lang.compare(code, Qt::CaseInsensitive) == 0) {
				currentLang = &language;
				currentSub = nullptr;
				return language;
			}
		}
		release.languages.push_back({
			.lang = code.toLower(),
			.title = title,
			.subblocks = {},
			.miscItems = {},
		});
		currentLang = &release.languages.back();
		currentSub = nullptr;
		return *currentLang;
	};

	auto ensureSub = [&](const QString &category, const QString &header) {
		auto defaultLang = [&]() -> LanguageBlock & {
			const auto isRu = category == QStringLiteral("Added")
				? header.contains(QString::fromUtf8("\xD0\x94\xD0\xBE\xD0\xB1\xD0\xB0\xD0\xB2"))
				: (header.contains(QString::fromUtf8("\xD0\x98\xD1\x81\xD0\xBF\xD1\x80\xD0\xB0\xD0\xB2"))
					|| header.contains(QString::fromUtf8("\xD0\x9E\xD0\xB1\xD0\xBD\xD0\xBE\xD0\xB2")));
			return ensureLang(
				isRu ? QStringLiteral("ru") : QStringLiteral("en"),
				isRu ? QString::fromUtf8("\xD0\xA0\xD1\x83\xD1\x81\xD1\x81\xD0\xBA\xD0\xB8\xD0\xB9") : QStringLiteral("English"));
		};
		auto &language = currentLang ? *currentLang : defaultLang();
		for (auto &s : language.subblocks) {
			if (s.category == category) {
				currentSub = &s;
				return;
			}
		}
		language.subblocks.push_back({
			.category = category,
			.header = header,
			.items = {},
		});
		currentSub = &language.subblocks.back();
	};

	for (auto line : lines) {
		line = line.trimmed();
		if (line.isEmpty()) {
			continue;
		}
		if (line.startsWith(QStringLiteral("<!--")) && !line.startsWith(QStringLiteral("<!-- ru"))) {
			continue;
		}
		if (line.startsWith(QStringLiteral("<!-- ru"))
			|| line.startsWith(QStringLiteral("# \u0427\u0442\u043e \u043d\u043e\u0432\u043e\u0433\u043e"), Qt::CaseInsensitive)
			|| line.compare(QStringLiteral("Ru:"), Qt::CaseInsensitive) == 0
			|| line.compare(QStringLiteral("Ru"), Qt::CaseInsensitive) == 0) {
			ensureLang(QStringLiteral("ru"), QString::fromUtf8("\xD0\xA0\xD1\x83\xD1\x81\xD1\x81\xD0\xBA\xD0\xB8\xD0\xB9"));
			continue;
		}
		if (line.compare(QStringLiteral("En:"), Qt::CaseInsensitive) == 0
			|| line.compare(QStringLiteral("En"), Qt::CaseInsensitive) == 0) {
			ensureLang(QStringLiteral("en"), QStringLiteral("English"));
			continue;
		}
		if (line.startsWith('#')) {
			auto rest = line.mid(line.indexOf(' ') + 1).trimmed();
			if (rest.startsWith(QStringLiteral("oxDesktop"), Qt::CaseInsensitive)) {
				rest = rest.mid(9).trimmed();
			}
			if (!rest.isEmpty() && rest[0].isDigit()) {
				ensureRelease(rest, QString());
				continue;
			}
		}
		if (line[0].isDigit()) {
			const auto paren = line.indexOf('(');
			auto ver = (paren > 0) ? line.left(paren).trimmed() : line;
			auto dateStr = QString();
			if (paren > 0) {
				const auto closeParen = line.indexOf(')', paren);
				if (closeParen > paren) {
					dateStr = line.mid(paren + 1, closeParen - paren - 1).trimmed();
				}
			}
			if (ver.contains('.')) {
				ensureRelease(ver, dateStr);
				continue;
			}
		}
		const auto clean = line.endsWith(':') ? line.left(line.size() - 1).trimmed() : line;
		if (clean.compare(QStringLiteral("Added"), Qt::CaseInsensitive) == 0
			|| clean.compare(QString::fromUtf8("\xD0\x94\xD0\xBE\xD0\xB1\xD0\xB0\xD0\xB2\xD0\xBB\xD0\xB5\xD0\xBD\xD0\xBE"), Qt::CaseInsensitive) == 0) {
			ensureSub(QStringLiteral("Added"), line);
			continue;
		}
		if (clean.compare(QStringLiteral("Fixes"), Qt::CaseInsensitive) == 0
			|| clean.compare(QString::fromUtf8("\xD0\x98\xD1\x81\xD0\xBF\xD1\x80\xD0\xB0\xD0\xB2\xD0\xBB\xD0\xB5\xD0\xBD\xD0\xBE"), Qt::CaseInsensitive) == 0
			|| clean.compare(QString::fromUtf8("\xD0\x98\xD1\x81\xD0\xBF\xD1\x80\xD0\xB0\xD0\xB2\xD0\xBB\xD0\xB5\xD0\xBD\xD0\xB8\xD1\x8F"), Qt::CaseInsensitive) == 0) {
			ensureSub(QStringLiteral("Fixes"), line);
			continue;
		}
		if (clean.compare(QStringLiteral("Updated"), Qt::CaseInsensitive) == 0
			|| clean.compare(QString::fromUtf8("\xD0\x9E\xD0\xB1\xD0\xBD\xD0\xBE\xD0\xB2\xD0\xBB\xD0\xB5\xD0\xBD\xD0\xBE"), Qt::CaseInsensitive) == 0) {
			ensureSub(QStringLiteral("Updated"), line);
			continue;
		}
		if (line.endsWith(':') && !clean.isEmpty()) {
			ensureSub(clean, line);
			continue;
		}
		if (line.startsWith(QStringLiteral("- ")) || line.startsWith(QStringLiteral("* "))) {
			const auto item = line.mid(2).trimmed();
			if (currentSub) {
				currentSub->items.push_back(item);
			} else if (currentLang) {
				currentLang->miscItems.push_back(item);
			}
			continue;
		}
	}
	return result;
}

} // namespace Extera::Changelog
