#include "oxdesk/oxdesk_icon_pack_validation.h"

#include <QtCore/QDir>
#include <QtCore/QJsonDocument>
#include <QtCore/QJsonObject>
#include <QtCore/QRegularExpression>
#include <QtCore/QSet>

#include <algorithm>
#include <vector>

namespace Extera::IconPacks::Validation {

bool ValidResourceName(const QString &name) {
	static const auto pattern = QRegularExpression(
		QStringLiteral("^[A-Za-z0-9_]{1,128}$"));
	return pattern.match(name).hasMatch();
}

bool SafeRelativePath(const QString &path) {
	if (path.isEmpty()
		|| path.startsWith(QLatin1Char('/'))
		|| path.startsWith(QLatin1Char('\\'))
		|| path.contains(QLatin1Char('\\'))
		|| path.contains(QLatin1Char(':'))
		|| path.contains(QChar::Null)
		|| QDir::isAbsolutePath(path)) {
		return false;
	}
	static const auto reservedDeviceName = QRegularExpression(
		QStringLiteral("^(?:CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])$"),
		QRegularExpression::CaseInsensitiveOption);
	const auto parts = path.split(QLatin1Char('/'), Qt::KeepEmptyParts);
	return !parts.isEmpty() && std::ranges::all_of(parts, [&](const QString &part) {
		if (part.isEmpty()
			|| part == QStringLiteral(".")
			|| part == QStringLiteral("..")
			|| part.endsWith(u'.')
			|| part.endsWith(u' ')
			|| std::ranges::any_of(part, [](QChar c) {
				return c.category() == QChar::Other_Control
					|| c == u'<'
					|| c == u'>'
					|| c == u'"'
					|| c == u'|'
					|| c == u'?'
					|| c == u'*';
			})) {
			return false;
		}
		const auto stem = part.section(u'.', 0, 0).trimmed();
		return !reservedDeviceName.match(stem).hasMatch();
	});
}

QByteArray WithoutJsonComments(const QByteArray &bytes) {
	auto result = QByteArray();
	auto quoted = false;
	auto line = false;
	auto block = false;
	for (auto i = 0; i < bytes.size(); ++i) {
		const auto c = bytes[i];
		const auto next = (i + 1 < bytes.size()) ? bytes[i + 1] : '\0';
		if (line) {
			if (c == '\n' || c == '\r') {
				line = false;
				result += c;
			}
		} else if (block) {
			if (c == '*' && next == '/') {
				block = false;
				++i;
			}
		} else if (quoted) {
			result += c;
			if (c == '\\' && i + 1 < bytes.size()) {
				result += bytes[++i];
			} else if (c == '"') {
				quoted = false;
			}
		} else if (c == '"') {
			quoted = true;
			result += c;
		} else if (c == '/' && (next == '/' || next == '*')) {
			line = (next == '/');
			block = !line;
			result += ' ';
			++i;
		} else {
			result += c;
		}
	}
	return block ? QByteArray() : result;
}

bool HasUniqueJsonObjectKeys(const QByteArray &json) {
	struct Container final {
		bool object = false;
		bool expectKey = false;
		QSet<QString> keys;
	};
	auto containers = std::vector<Container>();
	for (auto i = 0; i < json.size(); ++i) {
		const auto c = json[i];
		if (c == '"') {
			const auto start = i;
			for (++i; i < json.size(); ++i) {
				if (json[i] == '\\') {
					++i;
				} else if (json[i] == '"') {
					break;
				}
			}
			if (i >= json.size()) {
				return false;
			}
			if (!containers.empty()
				&& containers.back().object
				&& containers.back().expectKey) {
				auto wrapped = QByteArray("{\"key\":")
					+ json.mid(start, i - start + 1)
					+ '}';
				const auto parsed = QJsonDocument::fromJson(wrapped);
				if (!parsed.isObject()) {
					return false;
				}
				const auto key = parsed.object().value(QStringLiteral("key")).toString();
				if (containers.back().keys.contains(key)) {
					return false;
				}
				containers.back().keys.insert(key);
				containers.back().expectKey = false;
			}
		} else if (c == '{' || c == '[') {
			if (containers.size() >= 128) {
				return false;
			}
			containers.push_back({ .object = (c == '{'), .expectKey = (c == '{'), .keys = {} });
		} else if ((c == '}' || c == ']') && !containers.empty()) {
			containers.pop_back();
		} else if (c == ',' && !containers.empty() && containers.back().object) {
			containers.back().expectKey = true;
		}
	}
	return containers.empty();
}

QByteArray NormalizeSvg(const QByteArray &bytes) {
	if (!bytes.contains("<!DOCTYPE")) {
		return bytes;
	}
	static const auto standard = QRegularExpression(
		QStringLiteral("<!DOCTYPE\\s+svg\\s+PUBLIC\\s+[\"']-//W3C//DTD SVG 1\\.1//EN[\"']\\s+[\"']http://www\\.w3\\.org/Graphics/SVG/1\\.1/DTD/svg11\\.dtd[\"']\\s*>"));
	auto text = QString::fromUtf8(bytes);
	text.remove(standard);
	return text.toUtf8();
}

bool SafeSvg(const QByteArray &svg) {
	const auto text = QString::fromUtf8(svg);
	static const auto activeMarkup = QRegularExpression(
		QStringLiteral("<!\\s*(?:DOCTYPE|ENTITY)\\b|<\\s*(?:[A-Za-z_][\\w.-]*:)?(?:script|foreignObject|animate(?:Transform|Motion)?|set)\\b|<\\?xml-stylesheet\\b|\\son[a-z][\\w.-]*\\s*="),
		QRegularExpression::CaseInsensitiveOption);
	if (activeMarkup.match(text).hasMatch()) {
		return false;
	}
	static const auto href = QRegularExpression(
		QStringLiteral("(?:xlink:)?href\\s*=\\s*(?:\"([^\"]*)\"|'([^']*)')"),
		QRegularExpression::CaseInsensitiveOption);
	for (auto i = href.globalMatch(text); i.hasNext();) {
		const auto match = i.next();
		const auto value = (match.captured(1).isEmpty()
			? match.captured(2)
			: match.captured(1)).trimmed();
		if (!value.isEmpty()
			&& !value.startsWith(QLatin1Char('#'))
			&& !value.startsWith(QStringLiteral("data:image/png;base64,"), Qt::CaseInsensitive)
			&& !value.startsWith(QStringLiteral("data:image/jpeg;base64,"), Qt::CaseInsensitive)
			&& !value.startsWith(QStringLiteral("data:image/webp;base64,"), Qt::CaseInsensitive)) {
			return false;
		}
	}
	static const auto externalCss = QRegularExpression(
		QStringLiteral("url\\((?!#[A-Za-z0-9_.:-]+\\))|@import\\b"),
		QRegularExpression::CaseInsensitiveOption);
	return !externalCss.match(text).hasMatch();
}

} // namespace Extera::IconPacks::Validation
