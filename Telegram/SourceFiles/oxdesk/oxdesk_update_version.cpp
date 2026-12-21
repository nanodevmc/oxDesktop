#include "oxdesk/oxdesk_update_version.h"

#include <QtCore/QStringList>

namespace Extera::Update {

[[nodiscard]] std::vector<int> ParseVersion(QString version) {
	if (version.startsWith('v') || version.startsWith('V')) {
		version = version.mid(1);
	}
	const auto paren = version.indexOf('(');
	if (paren >= 0) {
		version = version.left(paren);
	}
	const auto dash = version.indexOf('-');
	if (dash >= 0) {
		version = version.left(dash);
	}
	version = version.trimmed();
	auto result = std::vector<int>();
	for (const auto &part : version.split('.')) {
		auto digits = QString();
		for (const auto ch : part) {
			if (!ch.isDigit()) {
				break;
			}
			digits += ch;
		}
		if (!digits.isEmpty()) {
			result.push_back(digits.toInt());
		}
	}
	while (result.size() < 4) {
		result.push_back(0);
	}
	return result;
}

} // namespace Extera::Update
