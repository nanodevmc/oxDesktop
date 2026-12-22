#include "extera/extera_strings_parser.h"

#include <utility>

namespace Extera {

std::vector<StringPair> ParseStringsContent(const QByteArray &content) {
	std::vector<StringPair> result;
	const char *p = content.constData();
	const char *end = p + content.size();
	auto readHexUnit = [&](const char *start) {
		if (end - start < 4) return -1;
		auto unit = 0;
		for (auto i = 0; i != 4; ++i) {
			const auto c = start[i];
			const auto digit = (c >= '0' && c <= '9') ? c - '0'
				: (c >= 'a' && c <= 'f') ? c - 'a' + 10
				: (c >= 'A' && c <= 'F') ? c - 'A' + 10
				: -1;
			if (digit < 0) return -1;
			unit = (unit << 4) | digit;
		}
		return unit;
	};
	auto appendCodePoint = [](QByteArray &target, unsigned int codePoint) {
		if (codePoint <= 0x7F) {
			target.append(char(codePoint));
		} else if (codePoint <= 0x7FF) {
			target.append(char(0xC0 | (codePoint >> 6)));
			target.append(char(0x80 | (codePoint & 0x3F)));
		} else if (codePoint <= 0xFFFF) {
			target.append(char(0xE0 | (codePoint >> 12)));
			target.append(char(0x80 | ((codePoint >> 6) & 0x3F)));
			target.append(char(0x80 | (codePoint & 0x3F)));
		} else {
			target.append(char(0xF0 | (codePoint >> 18)));
			target.append(char(0x80 | ((codePoint >> 12) & 0x3F)));
			target.append(char(0x80 | ((codePoint >> 6) & 0x3F)));
			target.append(char(0x80 | (codePoint & 0x3F)));
		}
	};

	auto skipWhitespacesAndComments = [&]() {
		while (p < end) {
			if (*p == ' ' || *p == '\t' || *p == '\r' || *p == '\n') {
				++p;
			} else if (*p == '/' && p + 1 < end && *(p + 1) == '/') {
				p += 2;
				while (p < end && *p != '\n') {
					++p;
				}
			} else if (*p == '/' && p + 1 < end && *(p + 1) == '*') {
				p += 2;
				while (p + 1 < end && !(*p == '*' && *(p + 1) == '/')) {
					++p;
				}
				if (p + 1 < end) {
					p += 2;
				}
			} else {
				break;
			}
		}
	};

	while (p < end) {
		skipWhitespacesAndComments();
		if (p >= end) break;
		if (*p != '"') {
			++p;
			continue;
		}
		// Read key
		++p;
		const char *keyStart = p;
		while (p < end && *p != '"' && *p != '\n') {
			++p;
		}
		if (p >= end || *p != '"') continue;
		QByteArray key(keyStart, int(p - keyStart));
		++p; // skip closing quote

		skipWhitespacesAndComments();
		if (p >= end || *p != '=') continue;
		++p; // skip '='

		skipWhitespacesAndComments();
		if (p >= end || *p != '"') continue;
		++p; // skip opening quote

		QByteArray value;
		while (p < end && *p != '"') {
			if (*p == '\\' && p + 1 < end) {
				++p;
				if (*p == 'n') {
					value.append('\n');
				} else if (*p == 'u' || *p == 'U') {
					const auto first = readHexUnit(p + 1);
					if (first >= 0) {
						auto codePoint = unsigned(first);
						if (first >= 0xD800 && first <= 0xDBFF
							&& end - p >= 11
							&& p[5] == '\\'
							&& (p[6] == 'u' || p[6] == 'U')) {
							const auto secondEscape = p + 5;
							const auto second = readHexUnit(secondEscape + 2);
							if (second >= 0xDC00 && second <= 0xDFFF) {
								codePoint = 0x10000
									+ ((unsigned(first) - 0xD800) << 10)
									+ (unsigned(second) - 0xDC00);
								appendCodePoint(value, codePoint);
								p = secondEscape + 5;
							} else {
								value.append('\\');
								value.append(*p);
							}
						} else if (first < 0xD800 || first > 0xDFFF) {
							appendCodePoint(value, codePoint);
							p += 4;
						} else {
							value.append('\\');
							value.append(*p);
						}
					} else {
						value.append('\\');
						value.append(*p);
					}
				} else if (*p == '"') {
					value.append('"');
				} else if (*p == '\\') {
					value.append('\\');
				} else {
					value.append('\\');
					value.append(*p);
				}
			} else {
				value.append(*p);
			}
			++p;
		}
		if (p < end && *p == '"') {
			++p; // skip closing quote
		}
		skipWhitespacesAndComments();
		if (p < end && *p == ';') {
			++p;
		}
		result.emplace_back(std::move(key), std::move(value));
	}
	return result;
}

} // namespace Extera
