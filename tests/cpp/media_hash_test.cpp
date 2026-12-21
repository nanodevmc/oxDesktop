#include "oxdesk/oxdesk_media_hash.h"

#include <QtCore/QFile>
#include <QtCore/QTemporaryDir>
#include <gtest/gtest.h>

using Extera::MediaCache::ComputeFileHash;

TEST(MediaHash, HandlesMissingAndSmallFiles) {
    const auto dir = QTemporaryDir();
    ASSERT_TRUE(dir.isValid());
    const auto path = dir.filePath(QStringLiteral("media"));
    EXPECT_TRUE(ComputeFileHash(path).isEmpty());
    auto file = QFile(path);
    ASSERT_TRUE(file.open(QIODevice::WriteOnly));
    ASSERT_EQ(file.write("abc"), 3);
    file.close();
    EXPECT_EQ(ComputeFileHash(path),
        QStringLiteral("ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad_3"));
}

TEST(MediaHash, ChangesWhenSampledContentChanges) {
    const auto dir = QTemporaryDir();
    ASSERT_TRUE(dir.isValid());
    auto file = QFile(dir.filePath(QStringLiteral("large")));
    ASSERT_TRUE(file.open(QIODevice::WriteOnly));
    const auto bytes = QByteArray(5 * 1024 * 1024, 'a');
    ASSERT_EQ(file.write(bytes), bytes.size());
    file.close();
    const auto before = ComputeFileHash(file.fileName());
    ASSERT_FALSE(before.isEmpty());
    ASSERT_TRUE(file.open(QIODevice::ReadWrite));
    ASSERT_TRUE(file.seek(bytes.size() / 2));
    ASSERT_EQ(file.write("b"), 1);
    file.close();
    EXPECT_NE(ComputeFileHash(file.fileName()), before);
}
