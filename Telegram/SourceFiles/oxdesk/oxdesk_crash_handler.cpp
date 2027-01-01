#include "oxdesk/oxdesk_crash_handler.h"
<<<<<<< HEAD
=======
#include "api/api_common.h"
#include "api/api_text_entities.h"
#include "base/random.h"
#include "apiwrap.h"
#include "core/application.h"
#include "main/main_account.h"
#include "main/main_domain.h"
#include "main/main_session.h"
#include "data/data_session.h"
#include "data/data_user.h"

#include <memory>
#include <utility>

#include <QtWidgets/QApplication>
#include <QtCore/QLocale>
#include <QtCore/QTimer>
#include <QtWidgets/QMessageBox>
#include <QtWidgets/QWidget>
>>>>>>> ac5ce4f1a79592bd201e41fcd8a496be2ec4c59d

#include <QtCore/QDir>
#include <QtCore/QFile>
#include <QtCore/QFileInfo>

#ifdef Q_OS_WIN
#include <windows.h>
#include <dbghelp.h>
#include <cstdio>
#include <cwchar>

#pragma comment(lib, "dbghelp.lib")
#endif // Q_OS_WIN

namespace Extera::CrashHandler {
namespace {

#ifdef Q_OS_WIN

wchar_t SummaryPath[MAX_PATH] = { 0 };
wchar_t DumpsPath[MAX_PATH] = { 0 };
LPTOP_LEVEL_EXCEPTION_FILTER Previous = nullptr;
volatile LONG Handling = 0;

// Everything below runs inside a crashed process: no heap, no Qt, only
// fixed buffers and plain Win32 calls.
struct Buffer {
	char data[16 * 1024] = { 0 };
	int size = 0;

	template <typename ...Args>
	void append(const char *format, Args... args) {
		if (size >= int(sizeof(data)) - 1) {
			return;
		}
		const auto written = _snprintf_s(
			data + size,
			sizeof(data) - size,
			_TRUNCATE,
			format,
			args...);
		size = (written < 0) ? int(sizeof(data)) - 1 : (size + written);
	}
};

Buffer CrashText;

void AppendModuleOffset(Buffer &buffer, const void *address) {
	auto module = HMODULE(nullptr);
	const auto found = GetModuleHandleExW(
		GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS
			| GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT,
		reinterpret_cast<LPCWSTR>(address),
		&module);
	if (!found || !module) {
		buffer.append("0x%p", address);
		return;
	}
	wchar_t path[MAX_PATH] = { 0 };
	GetModuleFileNameW(module, path, MAX_PATH);
	const wchar_t *name = path;
	for (auto i = path; *i; ++i) {
		if (*i == L'\\' || *i == L'/') {
			name = i + 1;
		}
	}
	char utf8[MAX_PATH * 3] = { 0 };
	WideCharToMultiByte(CP_UTF8, 0, name, -1, utf8, sizeof(utf8), nullptr, nullptr);
	buffer.append(
		"%s+0x%llx",
		utf8,
		static_cast<unsigned long long>(
			reinterpret_cast<const char*>(address)
				- reinterpret_cast<const char*>(module)));
}

void WriteSummary() {
	const auto file = CreateFileW(
		SummaryPath,
		GENERIC_WRITE,
		0,
		nullptr,
		CREATE_ALWAYS,
		FILE_ATTRIBUTE_NORMAL,
		nullptr);
	if (file == INVALID_HANDLE_VALUE) {
		return;
	}
	auto written = DWORD(0);
	WriteFile(file, CrashText.data, DWORD(CrashText.size), &written, nullptr);
	CloseHandle(file);
}

void WriteMinidump(EXCEPTION_POINTERS *info) {
	if (!DumpsPath[0]) {
		return;
	}
	SYSTEMTIME now;
	GetLocalTime(&now);
	wchar_t path[MAX_PATH] = { 0 };
	_snwprintf_s(
		path,
		MAX_PATH,
		_TRUNCATE,
		L"%soxdesktop-%04d%02d%02d-%02d%02d%02d.dmp",
		DumpsPath,
		now.wYear,
		now.wMonth,
		now.wDay,
		now.wHour,
		now.wMinute,
		now.wSecond);
	const auto file = CreateFileW(
		path,
		GENERIC_WRITE,
		0,
		nullptr,
		CREATE_ALWAYS,
		FILE_ATTRIBUTE_NORMAL,
		nullptr);
	if (file == INVALID_HANDLE_VALUE) {
		return;
	}
	auto exception = MINIDUMP_EXCEPTION_INFORMATION();
	exception.ThreadId = GetCurrentThreadId();
	exception.ExceptionPointers = info;
	exception.ClientPointers = FALSE;
	const auto written = MiniDumpWriteDump(
		GetCurrentProcess(),
		GetCurrentProcessId(),
		file,
		MINIDUMP_TYPE(MiniDumpNormal | MiniDumpWithThreadInfo),
		&exception,
		nullptr,
		nullptr);
	const auto error = written ? ERROR_SUCCESS : GetLastError();
	CloseHandle(file);
	if (!written) {
		DeleteFileW(path);
		CrashText.append("minidump failed: %lu\r\n", error);
		return;
	}
	char utf8[MAX_PATH * 3] = { 0 };
	WideCharToMultiByte(CP_UTF8, 0, path, -1, utf8, sizeof(utf8), nullptr, nullptr);
	CrashText.append("minidump: %s\r\n", utf8);
}

LONG WINAPI Filter(EXCEPTION_POINTERS *info) {
	if (InterlockedExchange(&Handling, 1) != 0) {
		return EXCEPTION_CONTINUE_SEARCH;
	}
	const auto record = info ? info->ExceptionRecord : nullptr;
	if (record) {
		CrashText.append(
			"exception 0x%08lX at ",
			static_cast<unsigned long>(record->ExceptionCode));
		AppendModuleOffset(CrashText, record->ExceptionAddress);
		if (record->ExceptionCode == EXCEPTION_ACCESS_VIOLATION
			&& record->NumberParameters >= 2) {
			const auto kind = record->ExceptionInformation[0];
			CrashText.append(
				" (%s 0x%llx)",
				(kind == 0) ? "read" : (kind == 1) ? "write" : "execute",
				static_cast<unsigned long long>(
					record->ExceptionInformation[1]));
		}
		CrashText.append("\r\n");
	}
	CrashText.append("thread %lu\r\nhandler stack:\r\n", GetCurrentThreadId());
	void *frames[64] = { nullptr };
	const auto count = RtlCaptureStackBackTrace(0, 64, frames, nullptr);
	for (auto i = 0; i != int(count); ++i) {
		CrashText.append("  #%02d ", i);
		AppendModuleOffset(CrashText, frames[i]);
		CrashText.append("\r\n");
	}
	WriteSummary();
	WriteMinidump(info);
	WriteSummary();
	return Previous ? Previous(info) : EXCEPTION_CONTINUE_SEARCH;
}

#endif // Q_OS_WIN

} // namespace

void Install(const QString &workingDir) {
#ifdef Q_OS_WIN
	const auto tdata = QDir(workingDir).filePath(QStringLiteral("tdata"));
	QDir().mkpath(tdata + QStringLiteral("/dumps"));
	const auto summary = QDir::toNativeSeparators(
		tdata + QStringLiteral("/last_crash.txt")).toStdWString();
	const auto dumps = QDir::toNativeSeparators(
		tdata + QStringLiteral("/dumps/")).toStdWString();
	if (summary.size() >= MAX_PATH || dumps.size() >= MAX_PATH - 40) {
		return;
	}
	wcsncpy_s(SummaryPath, summary.c_str(), _TRUNCATE);
	wcsncpy_s(DumpsPath, dumps.c_str(), _TRUNCATE);
	Previous = SetUnhandledExceptionFilter(Filter);
#else // Q_OS_WIN
	Q_UNUSED(workingDir);
#endif // Q_OS_WIN
}

QString TakeLastCrashSummary(const QString &workingDir) {
	const auto tdata = QDir(workingDir).filePath(QStringLiteral("tdata"));
	const auto path = tdata + QStringLiteral("/last_crash.txt");
	auto file = QFile(path);
	if (!file.open(QIODevice::ReadOnly)) {
		return QString();
	}
	const auto result = QString::fromUtf8(file.read(qint64(16) * 1024)).trimmed();
	file.close();
	const auto shown = tdata + QStringLiteral("/last_crash_shown.txt");
	QFile::remove(shown);
	if (!QFile::rename(path, shown)) {
		QFile::remove(path);
	}
	return result;
}

<<<<<<< HEAD
=======
QString ReportText(const QString &english, const QString &russian) {
	return (QLocale::system().language() == QLocale::Russian)
		? russian
		: english;
}

void SendReport(
		const QString &report,
		QPointer<QWidget> window) {
	const auto finish = [window](const QString &result) {
		if (!window) {
			return;
		}
		QMessageBox::information(window, u"oxDesktop"_q, result);
	};
	const auto current = []() -> Main::Session* {
		auto &domain = Core::App().domain();
		return (domain.started() && !Core::App().passcodeLocked())
			? domain.active().maybeSession()
			: nullptr;
	};
	const auto session = current();
	if (!session) {
		finish(ReportText(
			u"No signed-in account is available. The report was not sent."_q,
			u"Нет авторизованного аккаунта. Отчёт не отправлен."_q));
		return;
	}
	const auto finished = std::make_shared<bool>(false);
	const auto complete = [finished, finish](const QString &result) {
		if (std::exchange(*finished, true)) {
			return;
		}
		finish(result);
	};
	const auto failed = [complete] {
		complete(ReportText(
			u"Could not send the report."_q,
			u"Не удалось отправить отчёт."_q));
	};
	const auto send = [=] {
		if (*finished || current() != session) {
			failed();
			return;
		}
		const auto bot = session->data().peerByUsername(u"oxsup_bot"_q);
		if (!bot || !bot->asUser() || !bot->asUser()->isBot()) {
			failed();
			return;
		}
		const auto entities = Api::EntitiesToMTP(
			session,
			EntitiesInText{ EntityInText(
				EntityType::Blockquote,
				0,
				report.size(),
				u"1"_q) });
		session->api().request(MTPmessages_SendMessage(
			MTP_flags(0),
			bot->input(),
			MTPInputReplyTo(),
			MTP_string(report),
			MTP_long(base::RandomValue<uint64>()),
			MTPReplyMarkup(),
			entities,
			MTP_int(0),
			MTP_int(0),
			MTP_inputPeerEmpty(),
			MTPInputQuickReplyShortcut(),
			MTP_long(0),
			MTP_long(0),
			Api::SuggestToMTP({}),
			MTPInputRichMessage()
		)).done([=](const MTPUpdates &updates) {
			if (!*finished && current() == session) {
				session->api().applyUpdates(updates);
				complete(ReportText(
					u"Report sent to @oxsup_bot."_q,
					u"Отчёт отправлен боту @oxsup_bot."_q));
			}
		}).fail([=] { failed(); }).send();
	};
	if (session->data().peerByUsername(u"oxsup_bot"_q)) {
		send();
	} else {
		session->api().request(MTPcontacts_ResolveUsername(
			MTP_flags(0),
			MTP_string("oxsup_bot"),
			MTP_string()
		)).done([=](const MTPcontacts_ResolvedPeer &result) {
			if (!*finished && current() == session) {
				session->data().processUsers(result.data().vusers());
				session->data().processChats(result.data().vchats());
				send();
			}
		}).fail([=] { failed(); }).send();
	}
	QTimer::singleShot(20000, qApp, [=] {
		complete(ReportText(
			u"Delivery could not be confirmed. Check your connection."_q,
			u"Не удалось подтвердить доставку. Проверьте соединение."_q));
	});
}


>>>>>>> ac5ce4f1a79592bd201e41fcd8a496be2ec4c59d
} // namespace Extera::CrashHandler
