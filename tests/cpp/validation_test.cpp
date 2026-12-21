#include "oxdesk/oxdesk_icon_pack_validation.h"

#include <gtest/gtest.h>

#include <atomic>
#include <thread>
#include <vector>

using namespace Extera::IconPacks::Validation;

TEST(ResourceName, AcceptsAndroidNames) {
    EXPECT_TRUE(ValidResourceName(QStringLiteral("ic_chat_42")));
    EXPECT_TRUE(ValidResourceName(QString(128, u'a')));
}

TEST(ResourceName, RejectsInvalidNames) {
    for (const auto &name : { QString(), QStringLiteral("a/b"),
            QStringLiteral("a-b"), QStringLiteral("a b"), QString(129, u'a') }) {
        EXPECT_FALSE(ValidResourceName(name)) << name.toStdString();
    }
}

TEST(RelativePath, AcceptsNestedUnicodeFiles) {
    EXPECT_TRUE(SafeRelativePath(QStringLiteral("drawable/\u0438\u043a\u043e\u043d\u043a\u0430.png")));
    EXPECT_TRUE(SafeRelativePath(QStringLiteral("icon.png")));
}

TEST(RelativePath, RejectsTraversalAndDeviceNames) {
    for (const auto &path : { "", "../x", "a/../x", "./x", "/x", "a//b",
            "C:/x", "a\\b", "CON.txt", "aux", "LPT1.png", "a. ", "a?", "a/" }) {
        EXPECT_FALSE(SafeRelativePath(QString::fromUtf8(path))) << path;
    }
    EXPECT_FALSE(SafeRelativePath(QString(QChar::Null)));
}

TEST(JsonComments, PreservesStringsAndRemovesComments) {
    EXPECT_EQ(WithoutJsonComments(R"({"url":"https://a/b"})"),
        QByteArray(R"({"url":"https://a/b"})"));
    EXPECT_EQ(WithoutJsonComments("a/* comment */b"), QByteArray("a b"));
}

TEST(JsonComments, RejectsUnterminatedBlock) {
    EXPECT_TRUE(WithoutJsonComments("before /* unfinished").isEmpty());
    EXPECT_EQ(WithoutJsonComments("// comment\n{}"), QByteArray(" \n{}"));
}

TEST(JsonKeys, ChecksEachObjectAndDecodedKeys) {
    EXPECT_TRUE(HasUniqueJsonObjectKeys(R"({"a":1,"nested":{"a":2}})"));
    EXPECT_FALSE(HasUniqueJsonObjectKeys(R"({"a":1,"\u0061":2})"));
    EXPECT_FALSE(HasUniqueJsonObjectKeys(R"({"x":{"a":1,"a":2}})"));
    EXPECT_FALSE(HasUniqueJsonObjectKeys(R"({"unterminated)"));
}

TEST(JsonKeys, BoundsNesting) {
    EXPECT_FALSE(HasUniqueJsonObjectKeys(QByteArray(129, '[') + QByteArray(129, ']')));
}

TEST(Svg, RejectsActiveAndExternalContent) {
    for (const auto &svg : { "<svg><script/></svg>", "<svg onload='x'/>",
            "<svg><foreignObject/></svg>", "<svg><use href='https://x'/></svg>",
            "<svg><style>@import 'x';</style></svg>", "<!ENTITY x 'a'>" }) {
        EXPECT_FALSE(SafeSvg(svg)) << svg;
    }
}

TEST(Svg, AllowsLocalReferencesAndNormalizesDoctype) {
    const auto svg = QByteArray("<svg><use href='#shape'/></svg>");
    EXPECT_TRUE(SafeSvg(svg));
    EXPECT_EQ(NormalizeSvg(svg), svg);
    const auto withDoctype = QByteArray(
        "<!DOCTYPE svg PUBLIC \"-//W3C//DTD SVG 1.1//EN\" "
        "\"http://www.w3.org/Graphics/SVG/1.1/DTD/svg11.dtd\"><svg/>");
    EXPECT_FALSE(SafeSvg(withDoctype));
    EXPECT_TRUE(SafeSvg(NormalizeSvg(withDoctype)));
}

TEST(ConcurrentValidation, ReusesPatternsAcrossThreads) {
    auto failures = std::atomic<int>(0);
    auto workers = std::vector<std::thread>();
    for (auto i = 0; i != 8; ++i) {
        workers.emplace_back([&] {
            for (auto n = 0; n != 100; ++n) {
                if (!SafeRelativePath(QStringLiteral("icons/a.svg"))
                    || SafeSvg("<svg onload='x'/>")
                    || !HasUniqueJsonObjectKeys(R"({"a":1})")) {
                    ++failures;
                }
            }
        });
    }
    for (auto &worker : workers) {
        worker.join();
    }
    EXPECT_EQ(failures.load(), 0);
}
