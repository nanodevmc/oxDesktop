#include "extera/extera_math_parser.h"

#include <QtCore/QScopedValueRollback>

#include <algorithm>
#include <cmath>
#include <numbers>

namespace Extera {
namespace {

class MathParser final {
public:
	explicit MathParser(const QString &text) : _text(text) {
	}

	[[nodiscard]] std::optional<double> parse() {
		const auto result = expression();
		skipSpaces();
		if (!result || _position != _text.size()) {
			return std::nullopt;
		}
		return result;
	}

private:
	void skipSpaces() {
		while (_position < _text.size() && _text[_position].isSpace()) {
			++_position;
		}
	}

	[[nodiscard]] bool take(QChar ch) {
		skipSpaces();
		if (_position < _text.size() && _text[_position] == ch) {
			++_position;
			return true;
		}
		return false;
	}

	[[nodiscard]] bool take(const QString &str) {
		skipSpaces();
		if (QStringView(_text).mid(_position, str.size()).compare(str, Qt::CaseInsensitive) == 0) {
			_position += str.size();
			return true;
		}
		return false;
	}

	[[nodiscard]] std::optional<double> number() {
		skipSpaces();
		if (QStringView(_text).mid(_position, 2).compare(QStringLiteral("0x"), Qt::CaseInsensitive) == 0) {
			_position += 2;
			const auto start = _position;
			while (_position < _text.size()) {
				const auto ch = _text[_position];
				if ((ch >= '0' && ch <= '9')
					|| (ch >= 'a' && ch <= 'f')
					|| (ch >= 'A' && ch <= 'F')) {
					++_position;
				} else {
					break;
				}
			}
			if (start == _position) {
				return std::nullopt;
			}
			auto ok = false;
			const auto hexVal = _text.mid(start, _position - start).toULongLong(&ok, 16);
			return ok ? std::make_optional(double(hexVal)) : std::nullopt;
		}

		const auto start = _position;
		while (_position < _text.size()
			&& (_text[_position].isDigit()
				|| _text[_position] == '.'
				|| (!_inArguments && _text[_position] == ','))) {
			++_position;
		}
		if (start == _position) {
			return std::nullopt;
		}
		auto ok = false;
		auto val = _text.mid(start, _position - start).replace(',', '.').toDouble(&ok);
		if (!ok) {
			return std::nullopt;
		}
		if (_position < _text.size()) {
			const auto ch = _text[_position];
			if (ch == 'k' || ch == 'K' || ch == QChar(0x043A) || ch == QChar(0x041A)) {
				val *= 1000.0;
				++_position;
			} else if (ch == 'm' || ch == 'M' || ch == QChar(0x043C) || ch == QChar(0x041C)) {
				val *= 1000000.0;
				++_position;
			}
		}
		return val;
	}

	[[nodiscard]] std::optional<double> argument() {
		const auto guard = QScopedValueRollback(_inArguments, true);
		return expression();
	}

	[[nodiscard]] std::optional<double> factor() {
		if (take('(')) {
			const auto value = expression();
			return (value && take(')')) ? value : std::nullopt;
		} else if (take(QStringLiteral("sqrt")) || take(QChar(0x221A))) {
			if (take('(')) {
				const auto value = expression();
				return (value && take(')') && *value >= 0.)
					? std::make_optional(std::sqrt(*value))
					: std::nullopt;
			}
			const auto value = factor();
			return (value && *value >= 0.)
				? std::make_optional(std::sqrt(*value))
				: std::nullopt;
		} else if (take(QStringLiteral("sin"))) {
			if (take('(')) {
				const auto val = expression();
				return (val && take(')'))
					? std::make_optional(std::sin(*val * std::numbers::pi / 180.0))
					: std::nullopt;
			}
		} else if (take(QStringLiteral("cos"))) {
			if (take('(')) {
				const auto val = expression();
				return (val && take(')'))
					? std::make_optional(std::cos(*val * std::numbers::pi / 180.0))
					: std::nullopt;
			}
		} else if (take(QStringLiteral("tan"))) {
			if (take('(')) {
				const auto val = expression();
				return (val && take(')'))
					? std::make_optional(std::tan(*val * std::numbers::pi / 180.0))
					: std::nullopt;
			}
		} else if (take(QStringLiteral("abs"))) {
			if (take('(')) {
				const auto val = expression();
				return (val && take(')'))
					? std::make_optional(std::abs(*val))
					: std::nullopt;
			}
		} else if (take(QStringLiteral("round"))) {
			if (take('(')) {
				const auto val = expression();
				return (val && take(')'))
					? std::make_optional(std::round(*val))
					: std::nullopt;
			}
		} else if (take(QStringLiteral("min"))) {
			if (take('(')) {
				auto best = argument();
				while (best && take(',')) {
					const auto next = argument();
					if (!next) return std::nullopt;
					best = std::min(*best, *next);
				}
				return (best && take(')')) ? best : std::nullopt;
			}
		} else if (take(QStringLiteral("max"))) {
			if (take('(')) {
				auto best = argument();
				while (best && take(',')) {
					const auto next = argument();
					if (!next) return std::nullopt;
					best = std::max(*best, *next);
				}
				return (best && take(')')) ? best : std::nullopt;
			}
		} else if (take(QStringLiteral("log"))) {
			if (take('(')) {
				const auto val = expression();
				return (val && take(')') && *val > 0.)
					? std::make_optional(std::log10(*val))
					: std::nullopt;
			}
		} else if (take(QStringLiteral("ln"))) {
			if (take('(')) {
				const auto val = expression();
				return (val && take(')') && *val > 0.)
					? std::make_optional(std::log(*val))
					: std::nullopt;
			}
		} else if (take(QStringLiteral("pi"))) {
			return std::numbers::pi;
		} else if (take(QStringLiteral("e"))) {
			return std::numbers::e;
		}
		return number();
	}

	[[nodiscard]] static std::optional<char> FromSuperscript(QChar ch) {
		const auto u = ch.unicode();
		if (u == 0x2070) return '0';
		if (u == 0x00B9) return '1';
		if (u == 0x00B2) return '2';
		if (u == 0x00B3) return '3';
		if (u >= 0x2074 && u <= 0x2079) return char('0' + (u - 0x2070));
		if (u == 0x207A) return '+';
		if (u == 0x207B) return '-';
		if (u == 0x207D) return '(';
		if (u == 0x207E) return ')';
		return std::nullopt;
	}

	[[nodiscard]] std::optional<double> superscriptPower() {
		skipSpaces();
		if (_position >= _text.size() || !FromSuperscript(_text[_position])) {
			return std::nullopt;
		}
		QString subExpr;
		while (_position < _text.size()) {
			if (const auto ch = FromSuperscript(_text[_position])) {
				subExpr.append(QChar(*ch));
				++_position;
			} else {
				break;
			}
		}
		return MathParser(subExpr).parse();
	}

	[[nodiscard]] std::optional<double> power() {
		if (take('-')) {
			const auto value = power();
			return value ? std::make_optional(-*value) : std::nullopt;
		} else if (take('+')) {
			return power();
		}
		auto left = factor();
		if (!left) {
			return std::nullopt;
		}
		if (take('^')) {
			const auto right = power();
			return right
				? std::make_optional(std::pow(*left, *right))
				: std::nullopt;
		}
		skipSpaces();
		const auto before = _position;
		if (const auto superExp = superscriptPower()) {
			auto res = std::pow(*left, *superExp);
			if (take('^')) {
				const auto right = power();
				return right
					? std::make_optional(std::pow(res, *right))
					: std::nullopt;
			}
			return res;
		}
		if (_position != before) {
			return std::nullopt;
		}
		return left;
	}

	[[nodiscard]] std::optional<double> term() {
		auto left = power();
		while (left) {
			if (take('*') || take(QChar(0x00D7))) {
				const auto right = power();
				left = right ? std::make_optional(*left * *right) : std::nullopt;
			} else if (take('/') || take(QChar(0x00F7))) {
				const auto right = power();
				left = (right && *right != 0.)
					? std::make_optional(*left / *right)
					: std::nullopt;
			} else {
				break;
			}
		}
		return left;
	}

	[[nodiscard]] std::optional<double> expression() {
		auto left = term();
		while (left) {
			if (take('+')) {
				const auto right = term();
				if (!right) return std::nullopt;
				if (take('%')) {
					left = std::make_optional(*left * (1.0 + *right / 100.0));
				} else {
					left = std::make_optional(*left + *right);
				}
			} else if (take('-')) {
				const auto right = term();
				if (!right) return std::nullopt;
				if (take('%')) {
					left = std::make_optional(*left * (1.0 - *right / 100.0));
				} else {
					left = std::make_optional(*left - *right);
				}
			} else {
				break;
			}
		}
		return left;
	}

	const QString _text;
	qsizetype _position = 0;
	bool _inArguments = false;
};

} // namespace

std::optional<double> ParseMathExpression(const QString &text) {
    if (text.size() > 256) {
        return std::nullopt;
    }
    const auto value = MathParser(text).parse();
    return (value && std::isfinite(*value)) ? value : std::nullopt;
}

} // namespace Extera
