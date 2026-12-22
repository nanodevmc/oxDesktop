#include "extera/extera_math_parser.h"

#include <gtest/gtest.h>

#include <utility>

using namespace Extera;

TEST(MathParser, EvaluatesPrecedenceFunctionsAndPercentages) {
    for (const auto &[expression, expected] : {
        std::pair{ "2 + 3 * 4", 14. },
        std::pair{ "(2 + 3) * 4", 20. },
        std::pair{ "2 ^ 3 ^ 2", 512. },
        std::pair{ "100 + 15%", 115. },
        std::pair{ "100 - 15%", 85. },
        std::pair{ "sqrt(81) + abs(-2)", 11. },
        std::pair{ "sin(30)", .5 },
        std::pair{ "min(3, 5) + max(2, 8)", 11. },
        std::pair{ "0xff + 1", 256. },
        std::pair{ "2k + 1", 2001. },
    }) {
        const auto result = ParseMathExpression(QString::fromLatin1(expression));
        ASSERT_TRUE(result) << expression;
        EXPECT_NEAR(*result, expected, 1e-8) << expression;
    }
}

TEST(MathParser, RejectsInvalidAndExcessiveExpressions) {
    for (const auto expression : { "", "1/0", "sqrt(-1)", "log(0)", "(1+2",
            "1+", "garbage", "1 2", "2^99999", "0x" }) {
        EXPECT_FALSE(ParseMathExpression(QString::fromLatin1(expression))) << expression;
    }
    EXPECT_FALSE(ParseMathExpression(QString(257, QChar('-')) + QChar('1')));
    EXPECT_FALSE(ParseMathExpression(QString(257, QChar('(')) + QChar('1')));
}
