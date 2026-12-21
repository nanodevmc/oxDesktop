#include "oxdesk/oxdesk_plugin_qt_types.h"

#include <stdexcept>

namespace Extera::Plugins {

bool QtJsonType(QMetaType type) {
	switch (type.id()) {
	case QMetaType::Bool:
	case QMetaType::Int:
	case QMetaType::UInt:
	case QMetaType::LongLong:
	case QMetaType::ULongLong:
	case QMetaType::Double:
	case QMetaType::Float:
	case QMetaType::QString:
	case QMetaType::QStringList:
	case QMetaType::QVariantList:
	case QMetaType::QVariantMap:
	case QMetaType::QVariant:
		return true;
	default:
		return false;
	}
}

QVariant QtArgument(const QJsonValue &value, QMetaType type) {
	if (!QtJsonType(type)) {
		throw std::runtime_error("Unsupported Qt argument type");
	}
	auto result = value.toVariant();
	if (type.id() != QMetaType::QVariant && !result.convert(type)) {
		throw std::runtime_error("Cannot convert Qt argument");
	}
	return result;
}

} // namespace Extera::Plugins
