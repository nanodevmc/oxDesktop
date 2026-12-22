#pragma once

#include <QtCore/QDate>
#include <QtCore/QString>

#include <vector>

namespace Extera::Changelog {

struct SubBlock {
	QString category;
	QString header;
	std::vector<QString> items;
};

struct LanguageBlock {
	QString lang;
	QString title;
	std::vector<SubBlock> subblocks;
	std::vector<QString> miscItems;
};

struct StructuredRelease {
	QString version;
	QDate date;
	QString rawBody;
	std::vector<LanguageBlock> languages;
};

struct ParseOptions {
	QString fallbackVersion;
};

[[nodiscard]] std::vector<StructuredRelease> ParseReleases(
	const QString &text,
	const ParseOptions &options);

} // namespace Extera::Changelog
