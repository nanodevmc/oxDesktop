#include "oxdesk/oxdesk_plugin_qt_types.h"

#include <gtest/gtest.h>
#include <stdexcept>

using namespace Extera::Plugins;

TEST(PluginTypes, AllowsJsonCompatibleTypes) {
    EXPECT_TRUE(QtJsonType(QMetaType::fromType<QString>()));
    EXPECT_TRUE(QtJsonType(QMetaType::fromType<int>()));
    EXPECT_TRUE(QtJsonType(QMetaType::fromType<QVariantMap>()));
    EXPECT_FALSE(QtJsonType(QMetaType()));
    EXPECT_FALSE(QtJsonType(QMetaType::fromType<QByteArray>()));
}

TEST(PluginTypes, ConvertsArgumentsAndRejectsUnsupportedTypes) {
    const auto value = QtArgument(QJsonValue(42), QMetaType::fromType<int>());
    EXPECT_EQ(value.toInt(), 42);
    EXPECT_EQ(value.metaType(), QMetaType::fromType<int>());
    EXPECT_THROW({
        const auto result = QtArgument(QJsonValue(QStringLiteral("not a number")),
            QMetaType::fromType<int>());
        EXPECT_TRUE(result.isValid());
    }, std::runtime_error);
    EXPECT_THROW({
        const auto result = QtArgument(QJsonValue(1), QMetaType::fromType<QByteArray>());
        EXPECT_TRUE(result.isValid());
    }, std::runtime_error);
    EXPECT_EQ(QtArgument(QJsonValue(true), QMetaType::fromType<QVariant>()).toBool(), true);
}
