#include "oxdesk/oxdesk_plugin_hash.h"

#include <QtCore/QFile>
#include <QtCore/QTemporaryDir>
#include <gtest/gtest.h>

using Extera::PluginTrust::Sha256;

TEST(PluginHash, RejectsMissingFile) {
    const auto dir = QTemporaryDir();
    ASSERT_TRUE(dir.isValid());
    EXPECT_TRUE(Sha256(dir.filePath(QStringLiteral("missing"))).isEmpty());
}

TEST(PluginHash, HashesEmptyAndChangedFiles) {
    const auto dir = QTemporaryDir();
    ASSERT_TRUE(dir.isValid());
    auto file = QFile(dir.filePath(QStringLiteral("plugin")));
    ASSERT_TRUE(file.open(QIODevice::WriteOnly));
    file.close();
    EXPECT_EQ(Sha256(file.fileName()),
        QStringLiteral("e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"));
    ASSERT_TRUE(file.open(QIODevice::WriteOnly));
    ASSERT_EQ(file.write("abc"), 3);
    file.close();
    EXPECT_EQ(Sha256(file.fileName()),
        QStringLiteral("ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"));
}
