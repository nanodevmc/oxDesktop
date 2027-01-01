#include "oxdesk/oxdesk_box_buttons.h"
#include "extera/extera_plugins.h"
#include "oxdesk/oxdesk_update.h"
#include "extera/extera_plugins_ui.h"
#include "core/file_utilities.h"
#include "extera/extera_menu.h"

#pragma push_macro("slots")
#undef slots
#include <Python.h>
#pragma pop_macro("slots")

#include "api/api_common.h"
#include "api/api_editing.h"
#include "api/api_text_entities.h"
#include "apiwrap.h"
#include "base/call_delayed.h"
#include "core/application.h"
#include "core/version.h"
#include "data/data_channel.h"
#include "data/data_chat.h"
#include "data/data_folder.h"
#include "data/data_peer.h"
#include "data/data_message_reactions.h"
#include "data/data_session.h"
#include "data/data_user.h"
#include "dialogs/dialogs_main_list.h"
#include "dialogs/dialogs_indexed_list.h"
#include "oxdesk/oxdesk_config.h"
#include "oxdesk/oxdesk_views.h"
#include "history/history.h"
#include "history/history_widget.h"
#include "mainwidget.h"
#include "history/history_item.h"
#include "lang/lang_keys.h"
#include "lang/lang_instance.h"
#include "main/main_session.h"
#include "storage/localimageloader.h"
#include "storage/storage_media_prepare.h"
#include "settings.h"
#include "ui/basic_click_handlers.h"
#include "ui/boxes/confirm_box.h"
#include "ui/chat/attach/attach_prepare.h"
#include "ui/layers/generic_box.h"
#include "ui/text/text_entity.h"
#include "ui/vertical_list.h"
#include "ui/widgets/buttons.h"
#include "ui/widgets/labels.h"
#include "ui/wrap/vertical_layout.h"
#include "window/window_controller.h"
#include "window/window_session_controller.h"
#include "styles/style_layers.h"
#include "styles/style_settings.h"

#include "oxdesk/oxdesk_plugin_trust.h"
#include "oxdesk/oxdesk_plugin_qt_types.h"
#include "webview/webview_embed.h"

#include <atomic>
#include <array>
#include <chrono>
#include <future>
#include <memory>
#include <map>
#include <cstdio>
#include <string>
#include <stdexcept>
#include <deque>
#include <thread>
#include <QtCore/QMutex>
#include <QtCore/QCoreApplication>
#include <QtCore/QThread>
#include <QtCore/QTimer>
#include <QtCore/QDir>
#include <QtCore/QFile>
#include <QtCore/QStandardPaths>
#include <QtCore/QUrl>
#include <QtCore/QUrlQuery>

#ifdef Q_OS_WIN
#include <windows.h>
#endif // Q_OS_WIN
#ifdef Q_OS_LINUX
#include <cerrno>
#include <cstddef>
#include <cstdint>
#include <linux/audit.h>
#include <linux/filter.h>
#include <linux/sched.h>
#include <linux/seccomp.h>
#include <sys/prctl.h>
#include <sys/resource.h>
#include <sys/syscall.h>
#include <unistd.h>
#endif // Q_OS_LINUX
#include <QtCore/QJsonArray>
#include <QtCore/QJsonDocument>
#include <QtCore/QMetaMethod>
#include <QtCore/QMetaProperty>
#include <QtCore/QPointer>
#include <QtGui/QClipboard>
#include <QtGui/QGuiApplication>
#include <QtWidgets/QApplication>

#ifdef OXD_PLUGIN_BINDINGS_ENABLED
#include OXD_PLUGIN_BINDINGS_HEADER
#endif

namespace Extera::Plugins {
namespace {

[[nodiscard]] QString PythonLanguageCode() {
	const auto &language = Lang::GetInstance();
	if (language.isCustom()) {
		const auto base = language.baseId().trimmed();
		return !base.isEmpty() ? base : language.nativeName();
	}
	auto result = Lang::Id().trimmed().toLower();
	if (result.startsWith(u"oxdesktop_"_q)) {
		result = result.mid(10);
	}
	result = result.section(u'_', 0, 0).section(u'-', 0, 0);
	if (result.size() > 2) {
		result = result.left(2);
	}
	return result.isEmpty() ? u"en"_q : result;
}

struct State {
	bool started = false;
	// Python is started lazily when no plugin is installed: the runtime
	// costs tens of MB of RAM and a GIL round trip for every new message.
	bool deferred = false;
	bool starting = false;
	// Whether any plugin instance is loaded, re-read at most every 2s:
	// with none, new messages are not serialized and sent to Python.
	bool anyActive = true;
	crl::time activeCheckedAt = 0;
	bool available = false;
	QString error;
	PyThreadState *mainThread = nullptr;
	PyObject *dispatch = nullptr;
	rpl::event_stream<> listChanges;
	rpl::event_stream<> sdkChanges;
	rpl::event_stream<QString> settingsChanges;
	QString sdkNotified;
	QJsonObject sdkStatus;
	bool sdkRetry = false;
	bool eventInFlight = false;
	bool intentInFlight = false;
	std::deque<QJsonObject> recent;
	rpl::lifetime lifetime;
};

constexpr auto kHangTimeout = crl::time(10000);
// The interface thread not answering for this long while plugins run counts
// as a hang even outside a plugin call (a plugin thread holding the GIL or
// blocking a native callback): the next launch starts in safe mode.
constexpr auto kUiHangTimeout = crl::time(20000);
std::atomic<crl::time> CallStarted = 0;
std::atomic<crl::time> UiHeartbeat = 0;
std::atomic<bool> HangReported = false;
std::atomic<bool> WatchdogRunning = false;
std::atomic<int> PluginCallsInFlight = 0;
QMutex PluginCallMarkerMutex;

State &Instance() {
	static auto result = State();
	return result;
}

std::atomic<bool> BypassFlag = false;
std::atomic<int64> CurrentDialog = 0;
std::atomic<bool> ChatInputEvents = false;

#ifdef Q_OS_LINUX
// Linux builds use RHEL 8 kernel headers (4.18), which lack the numbers of
// newer syscalls. Without these the #ifdef blocks below silently dropped
// them from the filter: clone3 still created threads and io_uring could
// have bypassed the socket rules. These numbers come from the unified
// syscall table and are the same on x86_64 and aarch64.
#ifndef __NR_io_uring_setup
#define __NR_io_uring_setup 425
#endif
#ifndef __NR_io_uring_enter
#define __NR_io_uring_enter 426
#endif
#ifndef __NR_io_uring_register
#define __NR_io_uring_register 427
#endif
#ifndef __NR_open_tree
#define __NR_open_tree 428
#endif
#ifndef __NR_move_mount
#define __NR_move_mount 429
#endif
#ifndef __NR_fsopen
#define __NR_fsopen 430
#endif
#ifndef __NR_fsconfig
#define __NR_fsconfig 431
#endif
#ifndef __NR_fsmount
#define __NR_fsmount 432
#endif
#ifndef __NR_fspick
#define __NR_fspick 433
#endif
#ifndef __NR_pidfd_open
#define __NR_pidfd_open 434
#endif
#ifndef __NR_clone3
#define __NR_clone3 435
#endif
#ifndef __NR_pidfd_getfd
#define __NR_pidfd_getfd 438
#endif
#ifndef __NR_mount_setattr
#define __NR_mount_setattr 442
#endif

[[nodiscard]] bool InstallWorkerSyscallFilter() {
#if !defined(__x86_64__) && !defined(__aarch64__)
	return false;
#else
	auto filter = std::vector<sock_filter>();
	const auto statement = [&](uint16_t code, uint32_t value) {
		filter.push_back(sock_filter{ code, 0, 0, value });
	};
	const auto jump = [&](uint16_t code, uint32_t value, uint8_t yes, uint8_t no) {
		filter.push_back(sock_filter{ code, yes, no, value });
	};
	statement(BPF_LD | BPF_W | BPF_ABS,
		offsetof(struct seccomp_data, arch));
#if defined(__x86_64__)
	jump(BPF_JMP | BPF_JEQ | BPF_K, AUDIT_ARCH_X86_64, 1, 0);
#else
	jump(BPF_JMP | BPF_JEQ | BPF_K, AUDIT_ARCH_AARCH64, 1, 0);
#endif
	statement(BPF_RET | BPF_K, SECCOMP_RET_KILL_PROCESS);
	statement(BPF_LD | BPF_W | BPF_ABS,
		offsetof(struct seccomp_data, nr));
#if defined(__x86_64__)
	jump(BPF_JMP | BPF_JSET | BPF_K, __X32_SYSCALL_BIT, 0, 1);
	statement(BPF_RET | BPF_K, SECCOMP_RET_KILL_PROCESS);
#endif
	const auto deny = [&](int number, uint32_t error = EPERM) {
		jump(BPF_JMP | BPF_JEQ | BPF_K,
			uint32_t(number), 0, 1);
		statement(BPF_RET | BPF_K,
			SECCOMP_RET_ERRNO | (error & SECCOMP_RET_DATA));
	};
	for (const auto number : {
		#ifdef __NR_socket
		__NR_socket,
		#endif
		#ifdef __NR_socketpair
		__NR_socketpair,
		#endif
		#ifdef __NR_connect
		__NR_connect,
		#endif
		#ifdef __NR_bind
		__NR_bind,
		#endif
		#ifdef __NR_listen
		__NR_listen,
		#endif
		#ifdef __NR_accept
		__NR_accept,
		#endif
		#ifdef __NR_accept4
		__NR_accept4,
		#endif
		#ifdef __NR_sendto
		__NR_sendto,
		#endif
		#ifdef __NR_recvfrom
		__NR_recvfrom,
		#endif
		#ifdef __NR_sendmsg
		__NR_sendmsg,
		#endif
		#ifdef __NR_recvmsg
		__NR_recvmsg,
		#endif
		#ifdef __NR_execve
		__NR_execve,
		#endif
		#ifdef __NR_execveat
		__NR_execveat,
		#endif
		#ifdef __NR_fork
		__NR_fork,
		#endif
		#ifdef __NR_vfork
		__NR_vfork,
		#endif
		#ifdef __NR_unshare
		__NR_unshare,
		#endif
		#ifdef __NR_setns
		__NR_setns,
		#endif
		#ifdef __NR_mount
		__NR_mount,
		#endif
		#ifdef __NR_umount2
		__NR_umount2,
		#endif
		#ifdef __NR_pivot_root
		__NR_pivot_root,
		#endif
		#ifdef __NR_ptrace
		__NR_ptrace,
		#endif
		#ifdef __NR_process_vm_readv
		__NR_process_vm_readv,
		#endif
		#ifdef __NR_process_vm_writev
		__NR_process_vm_writev,
		#endif
		#ifdef __NR_io_uring_setup
		__NR_io_uring_setup,
		#endif
		#ifdef __NR_io_uring_enter
		__NR_io_uring_enter,
		#endif
		#ifdef __NR_io_uring_register
		__NR_io_uring_register,
		#endif
		#ifdef __NR_bpf
		__NR_bpf,
		#endif
		#ifdef __NR_perf_event_open
		__NR_perf_event_open,
		#endif
		#ifdef __NR_open_by_handle_at
		__NR_open_by_handle_at,
		#endif
		#ifdef __NR_name_to_handle_at
		__NR_name_to_handle_at,
		#endif
		#ifdef __NR_keyctl
		__NR_keyctl,
		#endif
		#ifdef __NR_add_key
		__NR_add_key,
		#endif
		#ifdef __NR_request_key
		__NR_request_key,
		#endif
		#ifdef __NR_open_tree
		__NR_open_tree,
		#endif
		#ifdef __NR_move_mount
		__NR_move_mount,
		#endif
		#ifdef __NR_fsopen
		__NR_fsopen,
		#endif
		#ifdef __NR_fsconfig
		__NR_fsconfig,
		#endif
		#ifdef __NR_fsmount
		__NR_fsmount,
		#endif
		#ifdef __NR_mount_setattr
		__NR_mount_setattr,
		#endif
		#ifdef __NR_fspick
		__NR_fspick,
		#endif
		#ifdef __NR_pidfd_open
		__NR_pidfd_open,
		#endif
		#ifdef __NR_pidfd_getfd
		__NR_pidfd_getfd,
		#endif
	}) {
		deny(number);
	}
#ifdef __NR_clone3
	deny(__NR_clone3, ENOSYS);
#endif
#ifdef __NR_clone
	constexpr auto kThreadFlags = uint32_t(
		CLONE_VM | CLONE_FS | CLONE_FILES | CLONE_SIGHAND | CLONE_THREAD
		| CLONE_SYSVSEM | CLONE_SETTLS | CLONE_PARENT_SETTID
		| CLONE_CHILD_CLEARTID | CLONE_CHILD_SETTID);
	constexpr auto kRequiredFlags = uint32_t(
		CLONE_VM | CLONE_SIGHAND | CLONE_THREAD);
	constexpr auto kFlagsOffset = offsetof(struct seccomp_data, args);
#if __BYTE_ORDER__ == __ORDER_LITTLE_ENDIAN__
	constexpr auto kLowOffset = kFlagsOffset;
	constexpr auto kHighOffset = kFlagsOffset + sizeof(uint32_t);
#else
	constexpr auto kLowOffset = kFlagsOffset + sizeof(uint32_t);
	constexpr auto kHighOffset = kFlagsOffset;
#endif
	// Allow shared-process threads while rejecting process and namespace flags.
	jump(BPF_JMP | BPF_JEQ | BPF_K, __NR_clone, 0, 10);
	statement(BPF_LD | BPF_W | BPF_ABS, kHighOffset);
	jump(BPF_JMP | BPF_JEQ | BPF_K, 0, 0, 6);
	statement(BPF_LD | BPF_W | BPF_ABS, kLowOffset);
	statement(BPF_ALU | BPF_AND | BPF_K, ~kThreadFlags);
	jump(BPF_JMP | BPF_JEQ | BPF_K, 0, 0, 3);
	statement(BPF_LD | BPF_W | BPF_ABS, kLowOffset);
	statement(BPF_ALU | BPF_AND | BPF_K, kRequiredFlags);
	jump(BPF_JMP | BPF_JEQ | BPF_K, kRequiredFlags, 1, 0);
	statement(BPF_RET | BPF_K, SECCOMP_RET_ERRNO | EPERM);
	statement(BPF_RET | BPF_K, SECCOMP_RET_ALLOW);
#endif
	statement(BPF_RET | BPF_K, SECCOMP_RET_ALLOW);
	const auto program = sock_fprog{
		static_cast<unsigned short>(filter.size()),
		filter.data(),
	};
	return prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0) == 0
		&& prctl(PR_SET_SECCOMP, SECCOMP_MODE_FILTER, &program) == 0;
#endif
}

[[nodiscard]] bool ApplyWorkerResourceLimits() {
	const auto set = [](int resource, rlim_t value) {
		const auto limits = rlimit{ value, value };
		return setrlimit(resource, &limits) == 0;
	};
	return set(RLIMIT_CORE, 0)
		&& set(RLIMIT_CPU, 120)
		&& set(RLIMIT_FSIZE, 16 * 1024 * 1024)
		&& set(RLIMIT_NOFILE, 128)
		&& set(RLIMIT_AS, 2ULL * 1024 * 1024 * 1024);
}
#endif // Q_OS_LINUX

class Gil final {
public:
	Gil() : _state(PyGILState_Ensure()) {
	}
	~Gil() {
		PyGILState_Release(_state);
	}

private:
	PyGILState_STATE _state;

};

[[nodiscard]] QString RuntimePath() {
#ifdef Q_OS_WIN
	return cExeDir() + u"python/"_q;
#elif defined(Q_OS_MAC)
	const auto inMacOS = cExeDir() + u"python/"_q;
	if (QFile::exists(inMacOS + u"extera/extera_host.py"_q) || QFile::exists(inMacOS + u"extera_host.py"_q)) {
		return inMacOS;
	}
	const auto inResources = cExeDir() + u"../Resources/python/"_q;
	if (QFile::exists(inResources + u"extera/extera_host.py"_q) || QFile::exists(inResources + u"extera_host.py"_q)) {
		return inResources;
	}
	return inMacOS;
#else
	const auto localToExe = cExeDir() + u"python/"_q;
	if (QFile::exists(localToExe + u"extera/extera_host.py"_q) || QFile::exists(localToExe + u"extera_host.py"_q)) {
		return localToExe;
	}
	const auto appData = QStandardPaths::writableLocation(QStandardPaths::AppLocalDataLocation) + u"/python/"_q;
	if (QFile::exists(appData + u"extera/extera_host.py"_q) || QFile::exists(appData + u"extera_host.py"_q)) {
		return appData;
	}
	const auto localShare = QDir::homePath() + u"/.local/share/oxDesktop/python/"_q;
	if (QFile::exists(localShare + u"extera/extera_host.py"_q) || QFile::exists(localShare + u"extera_host.py"_q)) {
		return localShare;
	}
	const auto systemShare = u"/usr/share/oxDesktop/python/"_q;
	if (QFile::exists(systemShare + u"extera/extera_host.py"_q) || QFile::exists(systemShare + u"extera_host.py"_q)) {
		return systemShare;
	}
	return QFile::exists(localToExe) ? localToExe : appData;
#endif
}

[[nodiscard]] QString DataPath() {
#ifdef Q_OS_WIN
	return cWorkingDir() + u"tdata/plugins/"_q;
#else
	if (cWorkingDir().isEmpty()) {
		return QStandardPaths::writableLocation(QStandardPaths::AppLocalDataLocation) + u"/plugins/"_q;
	}
	return cWorkingDir() + u"tdata/plugins/"_q;
#endif
}

[[nodiscard]] QString StartMarkerPath() {
	return DataPath() + u"starting.lock"_q;
}

[[nodiscard]] QString HangMarkerPath() {
	return DataPath() + u"plugin_hang.lock"_q;
}

[[nodiscard]] QString PluginCallMarkerPath() {
	return DataPath() + u"plugin_call.lock"_q;
}

void ShowAutoSafeModeBox(bool hang = false) {
	base::call_delayed(3000, [=] {
		const auto window = Core::App().activePrimaryWindow();
		const auto controller = window ? window->sessionController() : nullptr;
		if (!controller) {
			return;
		}
		controller->show(Ui::MakeConfirmBox({
			.text = (hang
				? tr::lng_oxd_safe_mode_hang()
				: tr::lng_extera_safe_mode_auto()),
			.confirmed = [=](const Fn<void()>& close) {
				close();
				UrlClickHandler::Open(u"tg://settings/extera/plugins"_q);
			},
			.confirmText = tr::lng_extera_safe_mode_open(),
			.title = tr::lng_extera_safe_mode_title(),
		}));
	});
}

void EnterAutoSafeMode(bool hang) {
	if (Extera::Bool(u"plugins_safe_mode"_q)
		|| Extera::Bool(u"plugins_no_auto_safe"_q)) {
		return;
	}
	Extera::Config::Instance().setBool(u"plugins_safe_mode"_q, true);
	Extera::Config::Instance().saveNow();
	ShowAutoSafeModeBox(hang);
}

void StartWatchdog() {
	if (WatchdogRunning.exchange(true)) {
		return;
	}
	const auto path = HangMarkerPath();
	UiHeartbeat = crl::now();
	const auto heartbeat = new QTimer(qApp);
	QObject::connect(heartbeat, &QTimer::timeout, [=] {
		if (!WatchdogRunning.load()) {
			heartbeat->deleteLater();
			return;
		}
		UiHeartbeat = crl::now();
		// The interface answers again: a hang marker written for a long
		// stall that ended by itself must not force safe mode next time.
		if (HangReported.load() && !CallStarted.load()) {
			HangReported = false;
			QFile::remove(path);
		}
	});
	heartbeat->start(1000);
	std::thread([path] {
		auto lastTick = crl::now();
		while (WatchdogRunning.load()) {
			std::this_thread::sleep_for(std::chrono::milliseconds(500));
			const auto now = crl::now();
			if (now - lastTick > 5000) {
				// The computer slept: no thread ran, nothing hung.
				UiHeartbeat = now;
			}
			lastTick = now;
			const auto started = CallStarted.load();
			const auto callHang = started
				&& (now - started) > kHangTimeout;
			const auto uiHang = (now - UiHeartbeat.load()) > kUiHangTimeout;
			if ((callHang || uiHang) && !HangReported.load()) {
				HangReported = true;
				auto marker = QFile(path);
				if (marker.open(QIODevice::WriteOnly)) {
					marker.write(uiHang ? "ui" : "call");
				}
			}
		}
	}).detach();
}

[[nodiscard]] QString FromPy(PyObject *object) {
	if (!object || !PyUnicode_Check(object)) {
		return QString();
	}
	Py_ssize_t size = 0;
	const auto data = PyUnicode_AsUTF8AndSize(object, &size);
	return data ? QString::fromUtf8(data, int(size)) : QString();
}

[[nodiscard]] Window::SessionController *ActiveController() {
	if (const auto window = Core::App().activePrimaryWindow()) {
		return window->sessionController();
	}
	return nullptr;
}

void ShowToast(const QString &text) {
	if (const auto controller = ActiveController()) {
		controller->showToast(text);
	}
}

void NotifySdkUpdate() {
	auto &state = Instance();
	if (!state.started) {
		return;
	}
	const auto status = state.sdkStatus;
	const auto version = status.value(u"version"_q).toString();
	if (status.value(u"state"_q).toString() != u"available"_q
		|| version.isEmpty() || version == state.sdkNotified) {
		return;
	}
	if (const auto controller = ActiveController()) {
		state.sdkNotified = version;
		Update::ShowSdkUpdateBox(controller);
	} else if (!state.sdkRetry) {
		state.sdkRetry = true;
		QTimer::singleShot(10000, qApp, [] {
			Instance().sdkRetry = false;
			NotifySdkUpdate();
		});
	}
}

[[nodiscard]] PeerData *ResolveDialog(
		not_null<Main::Session*> session,
		int64 dialogId) {
	const auto owner = &session->data();
	if (dialogId > 0) {
		if (const auto user = owner->peerLoaded(peerFromUser(UserId(dialogId)))) {
			return user;
		}
		return owner->peer(peerFromUser(UserId(dialogId)));
	} else if (dialogId < 0) {
		if (-dialogId >= 1000000000000LL) {
			const auto bare = uint64(-dialogId - 1000000000000LL);
			if (const auto channel = owner->peerLoaded(
					peerFromChannel(ChannelId(bare)))) {
				return channel;
			}
			return owner->peer(peerFromChannel(ChannelId(bare)));
		}
		const auto bare = BareId(-dialogId);
		if (const auto channel = owner->peerLoaded(
				peerFromChannel(ChannelId(bare)))) {
			return channel;
		}
		if (const auto chat = owner->peerLoaded(peerFromChat(ChatId(bare)))) {
			return chat;
		}
		return owner->peer(peerFromChannel(ChannelId(bare)));
	}
	return nullptr;
}

[[nodiscard]] EntityType TypeFromKind(
		const QString &kind,
		bool collapsed) {
	if (kind == u"bold"_q) {
		return EntityType::Bold;
	} else if (kind == u"italic"_q) {
		return EntityType::Italic;
	} else if (kind == u"underline"_q) {
		return EntityType::Underline;
	} else if (kind == u"strike"_q || kind == u"strikethrough"_q) {
		return EntityType::StrikeOut;
	} else if (kind == u"code"_q) {
		return EntityType::Code;
	} else if (kind == u"pre"_q) {
		return EntityType::Pre;
	} else if (kind == u"blockquote"_q || kind == u"blockquote_collapsed"_q) {
		return EntityType::Blockquote;
	} else if (kind == u"spoiler"_q) {
		return EntityType::Spoiler;
	} else if (kind == u"url"_q || kind == u"text_link"_q) {
		return EntityType::CustomUrl;
	} else if (kind == u"custom_emoji"_q) {
		return EntityType::CustomEmoji;
	}
	return EntityType::Invalid;
}

[[nodiscard]] EntitiesInText EntitiesFromJsonArray(const QJsonArray &array) {
	auto result = EntitiesInText();
	for (const auto &value : array) {
		auto type = EntityType::Invalid;
		auto offset = 0;
		auto length = 0;
		auto data = QString();
		const auto entry = value.toObject();
		if (!entry.isEmpty()) {
			type = TypeFromKind(
				entry.value(u"type"_q).toString(),
				entry.value(u"collapsed"_q).toBool());
			offset = entry.value(u"offset"_q).toInt();
			length = entry.value(u"length"_q).toInt();
			const auto document = entry.value(u"document_id"_q);
			if (entry.contains(u"url"_q)) {
				data = entry.value(u"url"_q).toString();
			} else if (entry.contains(u"language"_q)) {
				data = entry.value(u"language"_q).toString();
			} else if (document.isString()) {
				data = document.toString();
			} else if (!document.isUndefined()) {
				data = QString::number(double(document.toDouble()), 'f', 0);
			}
			if (type == EntityType::Blockquote
				&& entry.value(u"collapsed"_q).toBool()) {
				data = u"1"_q;
			}
		} else {
			const auto legacy = value.toArray();
			if (legacy.size() < 3) {
				continue;
			}
			const auto legacyKind = legacy[0].toString();
			type = TypeFromKind(
				legacyKind,
				legacyKind == u"blockquote_collapsed"_q);
			offset = legacy[1].toInt();
			length = legacy[2].toInt();
			data = legacy.size() > 3 ? legacy[3].toString() : QString();
			if (type == EntityType::Blockquote
				&& legacyKind == u"blockquote_collapsed"_q) {
				data = u"1"_q;
			}
		}
		if (type != EntityType::Invalid && length > 0) {
			result.push_back({ type, offset, length, data });
		}
	}
	return result;
}

[[nodiscard]] EntitiesInText ParseEntities(const QString &json) {
	return EntitiesFromJsonArray(
		QJsonDocument::fromJson(json.toUtf8()).array());
}

void SendFromPlugin(
		int64 dialogId,
		const QString &text,
		const QString &entities,
		int64 replyTo) {
	const auto controller = ActiveController();
	if (!controller) {
		return;
	}
	const auto session = &controller->session();
	const auto peer = (dialogId != 0)
		? ResolveDialog(session, dialogId)
		: (controller->activeChatCurrent().peer());
	if (!peer) {
		ShowToast(tr::lng_extera_plugins_no_chat(tr::now));
		return;
	}
	const auto history = session->data().history(peer);
	auto message = Api::MessageToSend(Api::SendAction(history));
	auto parsed = TextWithEntities{ text, ParseEntities(entities) };
	message.textWithTags = TextWithTags{
		parsed.text,
		TextUtilities::ConvertEntitiesToTextTags(parsed.entities),
	};
	if (replyTo > 0) {
		message.action.replyTo.messageId = FullMsgId(peer->id, MsgId(replyTo));
	}
	const auto guard = gsl::finally([] { BypassFlag = false; });
	BypassFlag = true;
	session->api().sendMessage(std::move(message));
}

void ShowAlert(const QString &payload) {
	const auto controller = ActiveController();
	if (!controller) {
		return;
	}
	const auto data = QJsonDocument::fromJson(payload.toUtf8()).object();
	const auto id = data.value(u"id"_q).toInt();
	const auto title = data.value(u"title"_q).toString();
	const auto message = data.value(u"message"_q).toString();
	const auto items = data.value(u"items"_q).toArray();
	const auto buttons = data.value(u"buttons"_q).toArray();
	controller->show(Box([=](not_null<Ui::GenericBox*> box) {
		const auto answered = std::make_shared<bool>(false);
		const auto answer = [=](int which) {
			if (*answered) {
				return;
			}
			*answered = true;
			(void)Call(u"alert_click"_q, QJsonObject{
				{ u"id"_q, id },
				{ u"which"_q, which },
			});
		};
		if (!title.isEmpty()) {
			box->setTitle(rpl::single(title));
		}
		if (!message.isEmpty()) {
			box->addRow(object_ptr<Ui::FlatLabel>(
				box,
				rpl::single(message),
				st::boxLabel))->setSelectable(true);
		}
		for (auto i = 0; i != items.size(); ++i) {
			const auto button = box->verticalLayout()->add(
				object_ptr<Ui::SettingsButton>(
					box,
					rpl::single(items[i].toString()),
					st::settingsButtonNoIcon));
			button->setClickedCallback([=] {
				answer(i);
				box->closeBox();
			});
		}
		// Plugin dialogs (AlertDialog) may have up to three buttons with long
		// texts. Widen the box to fit them in one row, or stack them as
		// full-width buttons when even a wide box is too narrow.
		auto entries = std::vector<std::pair<QString, int>>();
		auto natural = st::defaultBox.buttonPadding.left()
			+ st::defaultBox.buttonPadding.right();
		for (const auto &value : buttons) {
			const auto entry = value.toObject();
			const auto text = entry.value(u"text"_q).toString();
			entries.emplace_back(text, entry.value(u"which"_q).toInt());
			const auto probe = Ui::RoundButton(
				box,
				rpl::single(text),
				st::defaultBoxButton);
			natural += probe.width() + st::defaultBox.buttonPadding.left();
		}
		const auto maxWidth = st::boxWideWidth * 3 / 2;
		const auto width = std::clamp(natural, int(st::boxWideWidth), maxWidth)
			* std::clamp(Extera::Int(u"plugins_window_width_percent"_q), 40, 100) / 100;
		box->setWidth(width);
		if (natural > width) {
			const auto padding = st::boxRowPadding;
			Ui::AddSkip(box->verticalLayout());
			for (const auto &[text, which] : entries) {
				const auto button = box->addRow(
					object_ptr<Ui::RoundButton>(
						box,
						rpl::single(text),
						st::defaultActiveButton),
					style::margins(
						padding.left(),
						0,
						padding.right(),
						st::defaultBox.buttonPadding.top()));
				button->setTextTransform(
					Ui::RoundButtonTextTransform::NoTransform);
				button->setClickedCallback([=, which = which] {
					answer(which);
					box->closeBox();
				});
				box->widthValue() | rpl::on_next([=](int width) {
					button->setFullWidth(
						width - padding.left() - padding.right());
				}, button->lifetime());
			}
		} else {
			for (const auto &[text, which] : entries) {
				box->addButton(rpl::single(text), [=, which = which] {
					answer(which);
					box->closeBox();
				});
			}
		}
		if (buttons.isEmpty()) {
			box->addButton(tr::lng_close(), [=] { box->closeBox(); });
		}
		box->boxClosing(
		) | rpl::on_next([=] {
			if (!*answered) {
				answer(-2);
			}
		}, box->lifetime());
	}));
}

PyObject *NativeLog(PyObject *, PyObject *args) {
	const char *text = nullptr;
	if (!PyArg_ParseTuple(args, "s", &text)) {
		return nullptr;
	}
	LOG(("Plugins: %1").arg(QString::fromUtf8(text)));
	return Py_BuildValue("");
}

PyObject *NativeToast(PyObject *, PyObject *args) {
	const char *text = nullptr;
	if (!PyArg_ParseTuple(args, "s", &text)) {
		return nullptr;
	}
	const auto value = QString::fromUtf8(text);
	crl::on_main([=] { ShowToast(value); });
	return Py_BuildValue("");
}

PyObject *NativeOpenUrl(PyObject *, PyObject *args) {
	const char *text = nullptr;
	if (!PyArg_ParseTuple(args, "s", &text)) {
		return nullptr;
	}
	const auto value = QString::fromUtf8(text);
	crl::on_main([=] { UrlClickHandler::Open(value); });
	return Py_BuildValue("");
}

// Isolated plugin WebViews use the app's bundled cross-platform webview
// engine. Keep one app-owned window per plugin and only permit ordinary web
// navigation; the plugin worker never receives a Webview or QWidget object.
PyObject *NativeOpenPluginBrowser(PyObject *, PyObject *args) {
	const char *pluginId = nullptr;
	const char *text = nullptr;
	const char *title = nullptr;
	if (!PyArg_ParseTuple(args, "sss", &pluginId, &text, &title)) {
		return nullptr;
	}
	const auto id = QString::fromUtf8(pluginId);
	const auto url = QString::fromUtf8(text);
	const auto windowTitle = QString::fromUtf8(title);
	crl::on_main([=] {
		const auto parsed = QUrl(url, QUrl::StrictMode);
		if (!parsed.isValid() || parsed.host().isEmpty()
			|| (parsed.scheme() != u"http"_q && parsed.scheme() != u"https"_q)
			|| !parsed.userInfo().isEmpty()) {
			return;
		}
		static auto windows = std::map<QString, std::unique_ptr<Webview::Window>>();
		const auto i = windows.find(id);
		if (i != windows.end() && i->second && i->second->valid()) {
			i->second->navigate(url);
			return;
		}
		auto config = Webview::WindowConfig();
		config.mode = Webview::WindowMode::External;
		config.windowStyle = Webview::WindowStyle::Default;
		config.initialSize = QSize(960, 720);
		auto window = std::make_unique<Webview::Window>(nullptr, config);
		if (!window->valid()) {
			UrlClickHandler::Open(url);
			return;
		}
<<<<<<< HEAD
		window->setNavigationPolicyHandler([](QString target, bool) {
=======
		window->setNavigationPolicyHandler([](const QString &target, bool) {
>>>>>>> ac5ce4f1a79592bd201e41fcd8a496be2ec4c59d
			const auto parsed = QUrl(target, QUrl::StrictMode);
			return parsed.isValid() && !parsed.host().isEmpty()
				&& parsed.userInfo().isEmpty()
				&& (parsed.scheme() == u"http"_q || parsed.scheme() == u"https"_q);
		});
		window->navigate(url);
		if (auto widget = window->widget()) {
			widget->setWindowTitle(windowTitle.isEmpty()
				? u"oxDesktop Plugin Browser"_q
				: windowTitle.left(128));
		}
		windows[id] = std::move(window);
	});
	Py_RETURN_TRUE;
}

PyObject *NativeCopy(PyObject *, PyObject *args) {
	const char *text = nullptr;
	if (!PyArg_ParseTuple(args, "s", &text)) {
		return nullptr;
	}
	const auto value = QString::fromUtf8(text);
	crl::on_main([=] { QGuiApplication::clipboard()->setText(value); });
	return Py_BuildValue("");
}

PyObject *NativeSendMessage(PyObject *, PyObject *args) {
	long long dialog = 0;
	const char *text = nullptr;
	const char *entities = nullptr;
	long long reply = 0;
	if (!PyArg_ParseTuple(args, "LssL", &dialog, &text, &entities, &reply)) {
		return nullptr;
	}
	const auto textValue = QString::fromUtf8(text);
	const auto entitiesValue = QString::fromUtf8(entities);
	crl::on_main([=] {
		SendFromPlugin(dialog, textValue, entitiesValue, reply);
	});
	return Py_BuildValue("");
}

PyObject *NativeRunOnMain(PyObject *, PyObject *args) {
	PyObject *callable = nullptr;
	int delay = 0;
	if (!PyArg_ParseTuple(args, "O|i", &callable, &delay)) {
		return nullptr;
	}
	if (!PyCallable_Check(callable)) {
		return Py_BuildValue("");
	}
	Py_INCREF(callable);
	const auto run = [=] {
		auto gil = Gil();
		const auto result = PyObject_CallNoArgs(callable);
		if (!result) {
			PyErr_Print();
		}
		Py_XDECREF(result);
		Py_DECREF(callable);
	};
	if (delay > 0) {
		crl::on_main([=] { base::call_delayed(delay, run); });
	} else {
		crl::on_main(run);
	}
	return Py_BuildValue("");
}

PyObject *NativeShowAlert(PyObject *, PyObject *args) {
	const char *payload = nullptr;
	if (!PyArg_ParseTuple(args, "s", &payload)) {
		return nullptr;
	}
	const auto value = QString::fromUtf8(payload);
	crl::on_main([=] { ShowAlert(value); });
	return Py_BuildValue("");
}

PyObject *NativeGetCacheDir(PyObject *, PyObject *args) {
	const auto path = QStandardPaths::writableLocation(
		QStandardPaths::CacheLocation) + u"/plugins"_q;
	if (!QDir().mkpath(path)) {
		Py_RETURN_NONE;
	}
	const auto utf8 = path.toUtf8();
	return PyUnicode_FromStringAndSize(utf8.constData(), utf8.size());
}

PyObject *NativePluginsChanged(PyObject *, PyObject *args) {
	crl::on_main([] {
		NotifySdkUpdate();
		Instance().listChanges.fire({});
	});
	Py_RETURN_NONE;
}

PyObject *NativeSdkUpdateChanged(PyObject *, PyObject *args) {
	const char *payload = nullptr;
	if (!PyArg_ParseTuple(args, "|s", &payload)) {
		return nullptr;
	}
	const auto data = payload ? QByteArray(payload) : QByteArray();
	crl::on_main([data] {
		// Older SDKs notify without a payload.
		Instance().sdkStatus = data.isEmpty()
			? Call(u"sdk_update_status"_q).toObject()
			: QJsonDocument::fromJson(data).object();
		Instance().sdkChanges.fire({});
		NotifySdkUpdate();
	});
	Py_RETURN_NONE;
}

PyObject *NativeOpenPluginSettings(PyObject *, PyObject *args) {
	const char *id = nullptr;
	if (!PyArg_ParseTuple(args, "s", &id)) {
		return nullptr;
	}
	const auto value = QString::fromUtf8(id);
	crl::on_main([=] {
		if (const auto controller = ActiveController()) {
			ShowPluginSettings(controller, value);
		}
	});
	Py_RETURN_NONE;
}

PyObject *NativePickFile(PyObject *, PyObject *args) {
	const char *token = nullptr, *title = nullptr, *filter = nullptr;
	int multiple = 0;
	if (!PyArg_ParseTuple(args, "sssi", &token, &title, &filter, &multiple)) {
		return nullptr;
	}
	const auto request = QString::fromUtf8(token);
	const auto caption = QString::fromUtf8(title);
	const auto filters = QString::fromUtf8(filter);
	crl::on_main([=] {
		const auto finish = [=](FileDialog::OpenResult &&result) {
			auto paths = QJsonArray();
			for (const auto &path : result.paths) {
				paths.append(path);
			}
			if (Started()) {
				Call(u"file_picked"_q, QJsonObject{
					{ u"token"_q, request },
					{ u"paths"_q, paths },
				});
			}
		};
		const auto failed = [=] { finish(FileDialog::OpenResult()); };
		const auto parent = Core::App().getFileDialogParent();
		if (multiple) {
			FileDialog::GetOpenPaths(parent, caption, filters, finish, failed);
		} else {
			FileDialog::GetOpenPath(parent, caption, filters, finish, failed);
		}
	});
	Py_RETURN_NONE;
}

PyObject *NativeSettingsChanged(PyObject *, PyObject *args) {
	const char *id = nullptr;
	if (!PyArg_ParseTuple(args, "s", &id)) {
		return nullptr;
	}
	const auto value = QString::fromUtf8(id);
	crl::on_main([=] { Instance().settingsChanges.fire_copy(value); });
	return Py_BuildValue("");
}

PyObject *NativeCurrentPeer(PyObject *, PyObject *args) {
	if (const auto controller = ActiveController()) {
		if (const auto peer = controller->activeChatCurrent().peer()) {
			return PyLong_FromLongLong(DialogId(peer));
		}
	}
	return PyLong_FromLongLong(CurrentDialog.load());
}

PyObject *NativeSelfId(PyObject *, PyObject *args) {
	if (const auto controller = ActiveController()) {
		return PyLong_FromLongLong(
			int64(controller->session().userId().bare));
	}
	return PyLong_FromLongLong(0);
}

PyObject *NativeChatInputEvents(PyObject *, PyObject *args) {
	int enabled = 0;
	if (!PyArg_ParseTuple(args, "p", &enabled)) {
		return nullptr;
	}
	ChatInputEvents = (enabled != 0);
	Py_RETURN_NONE;
}

PyObject *NativeChatInput(PyObject *, PyObject *args) {
	long long dialog = 0;
	long long message = 0;
	const char *action = nullptr;
	const char *text = nullptr;
	if (!PyArg_ParseTuple(args, "Lss|L", &dialog, &action, &text, &message)) {
		return nullptr;
	}
	const auto operation = QString::fromUtf8(action);
	const auto value = QString::fromUtf8(text);
	crl::on_main([=] {
		const auto controller = ActiveController();
		const auto peer = controller ? controller->activeChatCurrent().peer() : nullptr;
		const auto widget = peer && DialogId(peer) == dialog
			? controller->content()->pluginHistoryWidget()
			: nullptr;
		if (widget && widget->peer() == peer) {
			widget->pluginInputAction(operation, value, message);
		}
	});
	Py_RETURN_NONE;
}

PyObject *NativeGetSelectedAccount(PyObject *, PyObject *args) {
	return PyLong_FromLongLong(0);
}

[[nodiscard]] Data::ReactionId SavedTagId(
		const QString &kind,
		const QString &value) {
	if (kind == u"emoji"_q && !value.isEmpty() && value != u"*"_q) {
		return { value };
	} else if (kind == u"custom"_q) {
		auto ok = false;
		const auto id = value.toULongLong(&ok);
		if (ok && id) {
			return { DocumentId(id) };
		}
	}
	return {};
}

PyObject *NativeSavedTagName(PyObject *, PyObject *args) {
	const char *kind = nullptr, *value = nullptr;
	if (!PyArg_ParseTuple(args, "ss", &kind, &value)) {
		return nullptr;
	}
	const auto id = SavedTagId(QString::fromUtf8(kind), QString::fromUtf8(value));
	const auto app = QCoreApplication::instance();
	if (id.empty() || !app) {
		Py_RETURN_NONE;
	}
	const auto read = [id] {
		if (const auto controller = ActiveController()) {
			auto &reactions = controller->session().data().reactions();
			const auto title = reactions.myTagTitle(id);
			static auto lastRefresh = std::chrono::steady_clock::time_point();
			const auto now = std::chrono::steady_clock::now();
			if (title.isEmpty() && now - lastRefresh > std::chrono::seconds(30)) {
				lastRefresh = now;
				reactions.refreshMyTags();
			}
			return title;
		}
		return QString();
	};
	auto title = QString();
	if (QThread::currentThread() == app->thread()) {
		title = read();
	} else {
		const auto result = std::make_shared<std::promise<QString>>();
		auto future = result->get_future();
		if (QMetaObject::invokeMethod(app, [read, result] {
			result->set_value(read());
		}, Qt::QueuedConnection)) {
			Py_BEGIN_ALLOW_THREADS
			if (future.wait_for(std::chrono::milliseconds(250))
				== std::future_status::ready) {
				title = future.get();
			}
			Py_END_ALLOW_THREADS
		}
	}
	if (title.isEmpty()) {
		Py_RETURN_NONE;
	}
	const auto utf8 = title.toUtf8();
	return PyUnicode_FromStringAndSize(utf8.constData(), utf8.size());
}

PyObject *NativeRenameSavedTag(PyObject *, PyObject *args) {
	const char *kind = nullptr, *value = nullptr, *name = nullptr;
	if (!PyArg_ParseTuple(args, "sss", &kind, &value, &name)) {
		return nullptr;
	}
	const auto id = SavedTagId(QString::fromUtf8(kind), QString::fromUtf8(value));
	const auto title = QString::fromUtf8(name);
	if (id.empty() || title.toUcs4().size() > 12) {
		PyErr_SetString(PyExc_ValueError, "Invalid saved reaction tag or title");
		return nullptr;
	}
	crl::on_main([=] {
		if (const auto controller = ActiveController()) {
			controller->session().data().reactions().renameTag(id, title);
		}
	});
	Py_RETURN_NONE;
}

PyObject *NativePeerInfo(PyObject *, PyObject *args) {
	long long dialog = 0;
	if (!PyArg_ParseTuple(args, "L", &dialog)) {
		return nullptr;
	}
	const auto controller = ActiveController();
	const auto peer = controller ? ResolveDialog(&controller->session(), dialog) : nullptr;
	if (!peer) {
		return Py_BuildValue("s", "{}");
	}
	auto info = QJsonObject{
		{ u"id"_q, QString::number(dialog) },
		{ u"dialog_id"_q, QString::number(dialog) },
		{ u"type"_q, peer->isUser()
			? u"user"_q
			: peer->isChat() ? u"chat"_q : u"channel"_q },
		{ u"name"_q, peer->name() },
		{ u"username"_q, peer->username() },
	};
	if (const auto user = peer->asUser()) {
		info.insert(u"phone"_q, user->phone());
		info.insert(u"bot"_q, user->isBot());
		info.insert(u"bare_id"_q, QString::number(peerToUser(peer->id).bare));
		info.insert(u"access_hash"_q, QString::number(user->accessHash()));
		info.insert(u"self"_q, user->isSelf());
		info.insert(u"full_loaded"_q, user->isFullLoaded());
		if (user->isFullLoaded()) {
			info.insert(u"about"_q, user->about());
		}
	} else if (const auto channel = peer->asChannel()) {
		info.insert(u"bare_id"_q, QString::number(peerToChannel(peer->id).bare));
		info.insert(u"access_hash"_q, QString::number(channel->accessHash()));
		info.insert(u"megagroup"_q, channel->isMegagroup());
		info.insert(u"left"_q, !channel->amIn());
		info.insert(u"kicked"_q, channel->isForbidden());
	} else if (const auto chat = peer->asChat()) {
		info.insert(u"bare_id"_q, QString::number(peerToChat(peer->id).bare));
		info.insert(u"left"_q, !chat->amIn());
		info.insert(u"kicked"_q, chat->isForbidden());
	}
	return Py_BuildValue("s",
		QJsonDocument(info).toJson(QJsonDocument::Compact).constData());
}

PyObject *NativeDialogIds(PyObject *, PyObject *) {
	const auto app = QCoreApplication::instance();
	if (!app) {
		return Py_BuildValue("s", "[]");
	}
	const auto read = [] {
		auto result = QJsonArray();
		if (const auto controller = ActiveController()) {
			const auto owner = &controller->session().data();
			const auto append = [&](not_null<Dialogs::MainList*> list) {
				for (const auto &row : list->indexed()->all()) {
					if (const auto peer = row->key().peer()) {
						result.append(QJsonObject{
							{ u"id"_q, QString::number(DialogId(peer)) },
							{ u"channel"_q, peer->isChannel() },
						});
					}
				}
			};
			append(owner->chatsList());
			if (const auto folder = owner->folderLoaded(Data::Folder::kId)) {
				append(folder->chatsList());
			}
		}
		return QJsonDocument(result).toJson(QJsonDocument::Compact);
	};
	auto json = QByteArray("[]");
	if (QThread::currentThread() == app->thread()) {
		json = read();
	} else {
		const auto result = std::make_shared<std::promise<QByteArray>>();
		auto future = result->get_future();
		if (QMetaObject::invokeMethod(app, [read, result] {
			result->set_value(read());
		}, Qt::QueuedConnection)) {
			Py_BEGIN_ALLOW_THREADS
			if (future.wait_for(std::chrono::milliseconds(250))
				== std::future_status::ready) {
				json = future.get();
			}
			Py_END_ALLOW_THREADS
		}
	}
	return Py_BuildValue("s", json.constData());
}

PyObject *NativeRequestFullUser(PyObject *, PyObject *args) {
	long long id = 0;
	if (!PyArg_ParseTuple(args, "L", &id)) {
		return nullptr;
	}
	crl::on_main([=] {
		if (const auto controller = ActiveController()) {
			if (const auto peer = ResolveDialog(&controller->session(), id)) {
				if (peer->isUser()) {
					controller->session().api().requestFullPeer(peer);
				}
			}
		}
	});
	Py_RETURN_NONE;
}

PyObject *NativeSavePluginConfig(PyObject *, PyObject *args) {
	crl::on_main([] {
		Core::App().saveSettings();
		if (const auto controller = ActiveController()) {
			controller->session().saveSettings();
		}
	});
	Py_RETURN_NONE;
}

PyObject *NativeGetHistory(PyObject *, PyObject *args) {
	long long dialog = 0;
	int limit = 20;
	if (!PyArg_ParseTuple(args, "L|i", &dialog, &limit)) {
		return nullptr;
	}
	limit = std::clamp(limit, 1, 500);
	auto &state = Instance();
	auto array = QJsonArray();
	for (auto it = state.recent.rbegin()
		; it != state.recent.rend() && array.size() < limit
		; ++it) {
		const auto itemDialog = it->value(u"dialog_id"_q).toString().toLongLong();
		if (itemDialog == dialog || int64(it->value(u"dialog_id"_q).toDouble()) == dialog) {
			array.append(*it);
		}
	}
	return Py_BuildValue("s",
		QJsonDocument(array).toJson(QJsonDocument::Compact).constData());
}

PyObject *NativeSendMedia(PyObject *, PyObject *args) {
	long long dialog = 0;
	const char *kind = nullptr;
	const char *path = nullptr;
	const char *caption = nullptr;
	const char *entities = nullptr;
	long long reply = 0;
	int highQuality = 0;
	if (!PyArg_ParseTuple(args, "LssssLp",
			&dialog, &kind, &path, &caption, &entities, &reply, &highQuality)) {
		return nullptr;
	}
	const auto kindValue = QString::fromUtf8(kind);
	const auto pathValue = QString::fromUtf8(path);
	const auto captionValue = QString::fromUtf8(caption);
	const auto entitiesValue = QString::fromUtf8(entities);
	crl::on_main([=] {
		const auto controller = ActiveController();
		if (!controller) {
			return;
		}
		const auto session = &controller->session();
		const auto peer = ResolveDialog(session, dialog);
		if (!peer) {
			ShowToast(tr::lng_extera_plugins_no_chat(tr::now));
			return;
		}
		if (!QFileInfo::exists(pathValue)) {
			ShowToast(u"File not found: "_q + pathValue);
			return;
		}
		auto file = Ui::PreparedFile(pathValue);
		file.caption = TextWithTags{
			captionValue,
			TextUtilities::ConvertEntitiesToTextTags(ParseEntities(entitiesValue)),
		};
		crl::async([=, file = std::move(file)]() mutable {
			Storage::PrepareDetails(file, 320, PhotoSideLimit());
			crl::on_main([=, file = std::move(file)]() mutable {
				const auto controller = ActiveController();
				if (!controller) {
					return;
				}
				const auto session = &controller->session();
				const auto peer = ResolveDialog(session, dialog);
				if (!peer) {
					return;
				}
				auto list = Ui::PreparedList();
				list.files.push_back(std::move(file));
				auto action = Api::SendAction(session->data().history(peer));
				if (reply > 0) {
					action.replyTo.messageId = FullMsgId(peer->id, MsgId(reply));
				}
				const auto photo = kindValue == u"photo"_q && !highQuality;
				BypassFlag = true;
				session->api().sendFiles(
					std::move(list),
					photo ? SendMediaType::Photo : SendMediaType::File,
					nullptr,
					action);
				BypassFlag = false;
			});
		});
	});
	return Py_BuildValue("");
}

PyObject *NativeEditMessage(PyObject *, PyObject *args) {
	long long dialog = 0;
	long long msgId = 0;
	const char *text = nullptr;
	const char *entities = nullptr;
	if (!PyArg_ParseTuple(args, "LLss", &dialog, &msgId, &text, &entities)) {
		return nullptr;
	}
	const auto textValue = QString::fromUtf8(text);
	const auto entitiesValue = QString::fromUtf8(entities);
	crl::on_main([=] {
		const auto controller = ActiveController();
		if (!controller) {
			return;
		}
		const auto session = &controller->session();
		const auto peer = ResolveDialog(session, dialog);
		if (!peer) {
			return;
		}
		const auto item = session->data().message(FullMsgId(peer->id, MsgId(msgId)));
		if (!item) {
			ShowToast(u"Message not found"_q);
			return;
		}
		Api::EditTextMessage(
			item,
			TextWithEntities{ textValue, ParseEntities(entitiesValue) },
			{},
			{},
			nullptr,
			nullptr,
			{});
	});
	return Py_BuildValue("");
}

class RawRequestBare {
public:
	RawRequestBare() = default;
	explicit RawRequestBare(QVector<mtpPrime> data) : _data(std::move(data)) {
	}

	[[nodiscard]] uint32 type() const {
		return _data.isEmpty() ? 0 : uint32(_data[0]);
	}

	template <typename Accumulator>
	void write(Accumulator &to) const {
		for (auto i = 1; i < _data.size(); ++i) {
			tl::Writer<Accumulator>::Put(to, uint32(_data[i]));
		}
	}

	template <typename Prime>
	[[nodiscard]] bool read(
			const Prime *&from,
			const Prime *end,
			uint32 cons = 0) {
		_data.clear();
		_data.push_back(mtpPrime(cons));
		while (from < end) {
			_data.push_back(mtpPrime(*from++));
		}
		return true;
	}

	[[nodiscard]] QByteArray bytes() const {
		return QByteArray(
			reinterpret_cast<const char*>(_data.constData()),
			qsizetype(_data.size()) * qsizetype(sizeof(mtpPrime)));
	}

	using ResponseType = tl::boxed<RawRequestBare>;

private:
	QVector<mtpPrime> _data;

};

using RawRequest = tl::boxed<RawRequestBare>;

PyObject *NativeSendRawRequest(PyObject *, PyObject *args) {
	const char *encoded = nullptr;
	const char *callbackId = nullptr;
	if (!PyArg_ParseTuple(args, "ss", &encoded, &callbackId)) {
		return nullptr;
	}
	const auto bytes = QByteArray::fromBase64(QByteArray(encoded));
	const auto callback = QString::fromUtf8(callbackId);
	const auto controller = ActiveController();
	if (!controller || bytes.size() < 4 || (bytes.size() % 4) != 0) {
		return PyLong_FromLongLong(0);
	}
	auto primes = QVector<mtpPrime>(bytes.size() / 4);
	memcpy(primes.data(), bytes.constData(), bytes.size());
	const auto session = &controller->session();
	const auto id = session->api().request(
		RawRequest(RawRequestBare(std::move(primes)))
	).done([=](const RawRequest &result) {
		Call(u"request_callback"_q, QJsonObject{
			{ u"id"_q, callback },
			{ u"raw"_q, QString::fromLatin1(result.bytes().toBase64()) },
		});
	}).fail([=](const MTP::Error &error) {
		Call(u"request_callback"_q, QJsonObject{
			{ u"id"_q, callback },
			{ u"error"_q, error.type() },
			{ u"code"_q, error.code() },
		});
	}).send();
	return PyLong_FromLongLong(id);
}

PyObject *NativeSendRequest(PyObject *, PyObject *args) {
	const char *requestJson = nullptr;
	const char *callbackId = nullptr;
	if (!PyArg_ParseTuple(args, "ss", &requestJson, &callbackId)) {
		return nullptr;
	}
	const auto payload = QJsonDocument::fromJson(
		QString::fromUtf8(requestJson).toUtf8()).object();
	const auto name = payload.value(u"request"_q).toString();
	const auto params = payload.value(u"params"_q).toObject();
	const auto callback = QString::fromUtf8(callbackId);
	const auto finish = [=](const QJsonObject &response, const QString &error) {
		Call(u"request_callback"_q, QJsonObject{
			{ u"id"_q, callback },
			{ u"response"_q, response },
			{ u"error"_q, error },
		});
	};
	const auto controller = ActiveController();
	if (!controller || name.isEmpty()) {
		return PyLong_FromLongLong(0);
	}
	const auto session = &controller->session();
	if (name == u"messages_setTyping"_q || name == u"setTyping"_q) {
		const auto peer = ResolveDialog(
			session,
			int64(params.value(u"peer"_q).toDouble()));
		if (!peer) {
			finish({}, u"peer not found"_q);
			return PyLong_FromLongLong(0);
		}
		const auto id = session->api().request(MTPmessages_SetTyping(
			MTP_flags(MTPmessages_SetTyping::Flag{}),
			peer->input(),
			MTP_int(0),
			MTP_sendMessageTypingAction()
		)).done([=](const MTPBool &result) {
			finish({}, QString());
		}).fail([=](const MTP::Error &error) {
			finish({}, error.type());
		}).send();
		return PyLong_FromLongLong(id);
	}
	if (name == u"account_updateStatus"_q || name == u"updateStatus"_q) {
		const auto offline = params.value(u"offline"_q).toBool();
		const auto id = session->api().request(MTPaccount_UpdateStatus(
			MTP_bool(offline)
		)).done([=](const MTPBool &result) {
			finish({}, QString());
		}).fail([=](const MTP::Error &error) {
			finish({}, error.type());
		}).send();
		return PyLong_FromLongLong(id);
	}
	LOG(("Plugins: send_request: unknown request %1").arg(name));
	return PyLong_FromLongLong(0);
}

PyObject *NativeViewsShowSheet(PyObject *, PyObject *args) {
	const char *payload = nullptr;
	if (!PyArg_ParseTuple(args, "s", &payload)) {
		return nullptr;
	}
	Extera::Views::ShowSheet(QString::fromUtf8(payload));
	return Py_BuildValue("");
}

PyObject *NativeViewsUpdate(PyObject *, PyObject *args) {
	const char *payload = nullptr;
	if (!PyArg_ParseTuple(args, "s", &payload)) {
		return nullptr;
	}
	Extera::Views::Update(QString::fromUtf8(payload));
	return Py_BuildValue("");
}

PyObject *NativeViewsDismissSheet(PyObject *, PyObject *args) {
	long long sheetId = 0;
	if (!PyArg_ParseTuple(args, "L", &sheetId)) {
		return nullptr;
	}
	Extera::Views::DismissSheet(sheetId);
	return Py_BuildValue("");
}

PyObject *NativeViewsRenderCanvas(PyObject *, PyObject *args) {
	long long canvasId = 0;
	int width = 0;
	int height = 0;
	const char *ops = nullptr;
	if (!PyArg_ParseTuple(args, "Liis", &canvasId, &width, &height, &ops)) {
		return nullptr;
	}
	Extera::Views::RenderCanvas(
		canvasId, QSize(width, height), QString::fromUtf8(ops));
	return Py_BuildValue("");
}

PyObject *NativeViewsDecodeBitmap(PyObject *, PyObject *args) {
	long long id = 0;
	PyObject *object = nullptr;
	int sample = 1;
	if (!PyArg_ParseTuple(args, "LOi", &id, &object, &sample)) {
		return nullptr;
	}
	char *data = nullptr;
	Py_ssize_t size = 0;
	if (PyBytes_AsStringAndSize(object, &data, &size) < 0) {
		return nullptr;
	}
	const auto result = Extera::Views::DecodeBitmap(
		id,
		QByteArray(data, size),
		sample);
	return Py_BuildValue("(ii)", result.width(), result.height());
}

PyObject *NativeMeasureText(PyObject *, PyObject *args) {
	const char *text = nullptr;
	int size = 16;
	int bold = 0;
	if (!PyArg_ParseTuple(args, "sii", &text, &size, &bold)) {
		return nullptr;
	}
	return PyFloat_FromDouble(Extera::Views::MeasureText(
		QString::fromUtf8(text), size, bool(bold)));
}

PyObject *NativeUiMetrics(PyObject *, PyObject *args) {
	return Py_BuildValue("s", Extera::Views::UiMetrics().toUtf8().constData());
}

PyObject *NativeThemeColor(PyObject *, PyObject *args) {
	const char *name = nullptr;
	if (!PyArg_ParseTuple(args, "s", &name)) {
		return nullptr;
	}
	return PyLong_FromLongLong(Extera::Views::ThemeColor(QString::fromUtf8(name)));
}

PyObject *NativeAppVersion(PyObject *, PyObject *args) {
	return Py_BuildValue("s", AppVersionStr);
}

PyObject *NativeAppVersionFull(PyObject *, PyObject *args) {
	return PyLong_FromLongLong(AppVersion);
}

QHash<quint64, QPointer<QObject>> QtObjects;
quint64 NextQtObject = 1;

quint64 QtObjectId(QObject *object) {
	if (!object) {
		return 0;
	}
	for (auto i = QtObjects.begin(); i != QtObjects.end();) {
		if (!i.value()) {
			i = QtObjects.erase(i);
		} else if (i.value() == object) {
			return i.key();
		} else {
			++i;
		}
	}
	if (QtObjects.size() >= 4096) {
		throw std::runtime_error("Qt object limit reached");
	}
	const auto id = NextQtObject++;
	QtObjects.insert(id, object);
	return id;
}

#ifdef OXD_PLUGIN_BINDINGS_ENABLED
#include OXD_PLUGIN_BINDINGS_GENERATED
#endif

QJsonObject QtBridge(const QJsonObject &request) {
	if (!qApp || QThread::currentThread() != qApp->thread()) {
		throw std::runtime_error("Qt bridge requires the UI thread");
	}
	const auto op = request.value(u"op"_q).toString();
	if (op == u"root"_q) {
		const auto kind = request.value(u"kind"_q).toString();
		auto object = (kind == u"focus"_q)
			? QApplication::focusWidget()
			: QApplication::activeWindow();
		return { { u"id"_q, QString::number(QtObjectId(object)) } };
	}
	auto valid = false;
	const auto id = request.value(u"id"_q).toString().toULongLong(&valid);
	const auto i = QtObjects.find(id);
	if (!valid || i == QtObjects.end() || !i.value()) {
		throw std::runtime_error("Qt object has been destroyed");
	}
	const auto object = i.value().data();
	const auto meta = object->metaObject();
	if (op == u"describe"_q) {
		auto methods = QJsonArray();
		auto properties = QJsonArray();
		for (auto n = 0; n != meta->methodCount(); ++n) {
			const auto method = meta->method(n);
			if (method.access() == QMetaMethod::Public) {
				methods.push_back(QString::fromLatin1(method.methodSignature()));
			}
		}
		for (auto n = 0; n != meta->propertyCount(); ++n) {
			properties.push_back(QString::fromLatin1(meta->property(n).name()));
		}
		return {
			{ u"class"_q, QString::fromLatin1(meta->className()) },
			{ u"methods"_q, methods },
			{ u"properties"_q, properties },
		};
	} else if (op == u"children"_q) {
		auto children = QJsonArray();
		for (const auto child : object->children()) {
			children.push_back(QJsonObject{
				{ u"id"_q, QString::number(QtObjectId(child)) },
				{ u"class"_q, QString::fromLatin1(child->metaObject()->className()) },
			});
		}
		return { { u"children"_q, children } };
	} else if (op == u"get"_q || op == u"set"_q) {
		const auto name = request.value(u"name"_q).toString().toLatin1();
		const auto index = meta->indexOfProperty(name.constData());
		if (index < 0) {
			throw std::runtime_error("Unknown Qt property");
		}
		const auto property = meta->property(index);
		if (!QtJsonType(property.metaType())) {
			throw std::runtime_error("Unsupported Qt property type");
		}
		if (op == u"set"_q) {
			if (!property.isWritable() || !property.write(object,
					QtArgument(request.value(u"value"_q), property.metaType()))) {
				throw std::runtime_error("Cannot write Qt property");
			}
			return {};
		}
		if (!property.isReadable()) {
			throw std::runtime_error("Cannot read Qt property");
		}
		return { { u"value"_q, QJsonValue::fromVariant(property.read(object)) } };
	} else if (op == u"invoke"_q) {
		const auto name = request.value(u"name"_q).toString().toLatin1();
		const auto values = request.value(u"args"_q).toArray();
		if (values.size() > 10) {
			throw std::runtime_error("Too many Qt arguments");
		}
		auto selected = QMetaMethod();
		for (auto n = 0; n != meta->methodCount(); ++n) {
			const auto method = meta->method(n);
			if (method.access() != QMetaMethod::Public
				|| method.parameterCount() != values.size()
				|| (method.name() != name && method.methodSignature() != name)) {
				continue;
			}
			if (selected.isValid()) {
				throw std::runtime_error("Ambiguous Qt method; use its full signature");
			}
			selected = method;
		}
		if (!selected.isValid()) {
#ifdef OXD_PLUGIN_BINDINGS_ENABLED
			auto result = QVariant();
			if (InvokeGeneratedQt(object, name, values, result)) {
				return { { u"value"_q, QJsonValue::fromVariant(result) } };
			}
#endif
			throw std::runtime_error("Unknown Qt method");
		}
		auto storage = std::array<QVariant, 10>();
		auto arguments = std::array<QGenericArgument, 10>();
		for (auto n = 0; n != values.size(); ++n) {
			const auto type = selected.parameterMetaType(n);
			storage[n] = QtArgument(values[n], type);
			arguments[n] = QGenericArgument(
				type.name(),
				(type.id() == QMetaType::QVariant)
					? static_cast<const void*>(&storage[n])
					: storage[n].constData());
		}
		const auto type = selected.returnMetaType();
		if (type.id() != QMetaType::Void && !QtJsonType(type)) {
			throw std::runtime_error("Unsupported Qt return type");
		}
		auto result = (type.id() == QMetaType::Void) ? QVariant() : QVariant(type);
		auto variantResult = QVariant();
		const auto ret = (type.id() == QMetaType::Void)
			? QGenericReturnArgument()
			: (type.id() == QMetaType::QVariant)
			? QGenericReturnArgument(type.name(), &variantResult)
			: QGenericReturnArgument(type.name(), result.data());
		if (!selected.invoke(object, Qt::DirectConnection, ret,
				arguments[0], arguments[1], arguments[2], arguments[3],
				arguments[4], arguments[5], arguments[6], arguments[7],
				arguments[8], arguments[9])) {
			throw std::runtime_error("Qt method invocation failed");
		}
		return { { u"value"_q, QJsonValue::fromVariant(
			(type.id() == QMetaType::QVariant) ? variantResult : result) } };
	}
	throw std::runtime_error("Unknown Qt bridge operation");
}

PyObject *NativeQtBridge(PyObject *, PyObject *args) {
	const char *payload = nullptr;
	if (!PyArg_ParseTuple(args, "s", &payload)) {
		return nullptr;
	}
	const auto request = QJsonDocument::fromJson(QByteArray(payload)).object();
	try {
		const auto result = QJsonDocument(QtBridge(request)).toJson(
			QJsonDocument::Compact);
		return PyUnicode_FromStringAndSize(result.constData(), result.size());
	} catch (const std::exception &error) {
		PyErr_SetString(PyExc_RuntimeError, error.what());
		return nullptr;
	}
}

PyObject *NativeCapabilities(PyObject *, PyObject *args) {
	return Py_BuildValue(
		"{s:i,s:i,s:i,s:i,s:i}",
		"qt.meta", 1,
		"telegram.requests", 1,
		"messages.send", 1,
		"messages.history", 1,
		"hooks.events", 1);
}

QMutex gUiOverridesMutex;
base::flat_map<QString, base::flat_map<QString, UiOverride>> gUiOverrides;
// Lets paint code skip the mutex while no plugin overrides any UI.
std::atomic<bool> gHasUiOverrides = false;

[[nodiscard]] std::optional<QColor> ParseHexColor(const QString &hex) {
	if (hex.isEmpty()) {
		return std::nullopt;
	}
	const auto color = QColor(hex);
	return color.isValid() ? std::make_optional(color) : std::nullopt;
}

PyObject *NativeSetUiOverride(PyObject *, PyObject *args) {
	const char *pluginId = nullptr;
	const char *target = nullptr;
	PyObject *dict = nullptr;
	if (!PyArg_ParseTuple(args, "ssO", &pluginId, &target, &dict) || !PyDict_Check(dict)) {
		PyErr_SetString(PyExc_TypeError, "Expected (str, str, dict)");
		return nullptr;
	}
	UiOverride props;
	auto getStr = [&](const char *k) -> QString {
		if (const auto v = PyDict_GetItemString(dict, k); v && PyUnicode_Check(v)) {
			return QString::fromUtf8(PyUnicode_AsUTF8(v));
		}
		return QString();
	};
	auto getFloat = [&](const char *k, float64 def) -> float64 {
		if (const auto v = PyDict_GetItemString(dict, k); v && (PyFloat_Check(v) || PyLong_Check(v))) {
			return PyFloat_AsDouble(v);
		}
		return def;
	};
	props.shape = getStr("shape");
	props.widthScale = std::clamp(getFloat("width_scale", 1.0), 0.3, 3.0);
	props.heightScale = std::clamp(getFloat("height_scale", 1.0), 0.3, 3.0);
	props.cornerRadius = getFloat("corner_radius", -1.0);
	props.borderWidth = getFloat("border_width", -1.0);
	props.bgColor = ParseHexColor(getStr("bg_color"));
	props.borderColor = ParseHexColor(getStr("border_color"));
	if (const auto v = PyDict_GetItemString(dict, "alpha"); v && PyLong_Check(v)) {
		props.alpha = std::clamp(int(PyLong_AsLong(v)), 0, 255);
	}
	if (const auto v = PyDict_GetItemString(dict, "visible"); v && PyBool_Check(v)) {
		props.visible = (v == Py_True);
	}
	SetUiOverride(QString::fromUtf8(pluginId), QString::fromUtf8(target), props);
	Py_RETURN_NONE;
}

PyObject *NativeClearUiOverride(PyObject *, PyObject *args) {
	const char *pluginId = nullptr;
	const char *target = "";
	if (!PyArg_ParseTuple(args, "s|s", &pluginId, &target)) {
		return nullptr;
	}
	ClearUiOverrides({ QString::fromUtf8(pluginId), QString::fromUtf8(target) });
	Py_RETURN_NONE;
}

PyMethodDef NativeMethods[] = {
	{ "native_capabilities", NativeCapabilities, METH_NOARGS, nullptr },
	{ "qt_bridge", NativeQtBridge, METH_VARARGS, nullptr },
	{ "log", NativeLog, METH_VARARGS, nullptr },
	{ "toast", NativeToast, METH_VARARGS, nullptr },
	{ "open_url", NativeOpenUrl, METH_VARARGS, nullptr },
	{ "open_plugin_browser", NativeOpenPluginBrowser, METH_VARARGS, nullptr },
	{ "copy", NativeCopy, METH_VARARGS, nullptr },
	{ "send_message", NativeSendMessage, METH_VARARGS, nullptr },
	{ "run_on_main", NativeRunOnMain, METH_VARARGS, nullptr },
	{ "show_alert", NativeShowAlert, METH_VARARGS, nullptr },
	{ "settings_changed", NativeSettingsChanged, METH_VARARGS, nullptr },
	{ "get_cache_dir", NativeGetCacheDir, METH_VARARGS, nullptr },
	{ "plugins_changed", NativePluginsChanged, METH_VARARGS, nullptr },
	{ "sdk_update_changed", NativeSdkUpdateChanged, METH_VARARGS, nullptr },
	{ "open_plugin_settings", NativeOpenPluginSettings, METH_VARARGS, nullptr },
	{ "pick_file", NativePickFile, METH_VARARGS, nullptr },
	{ "current_peer", NativeCurrentPeer, METH_VARARGS, nullptr },
	{ "chat_input", NativeChatInput, METH_VARARGS, nullptr },
	{ "chat_input_events", NativeChatInputEvents, METH_VARARGS, nullptr },
	{ "get_selected_account", NativeGetSelectedAccount, METH_VARARGS, nullptr },
	{ "self_id", NativeSelfId, METH_VARARGS, nullptr },
	{ "peer_info", NativePeerInfo, METH_VARARGS, nullptr },
	{ "dialog_ids", NativeDialogIds, METH_NOARGS, nullptr },
	{ "request_full_user", NativeRequestFullUser, METH_VARARGS, nullptr },
	{ "save_plugin_config", NativeSavePluginConfig, METH_NOARGS, nullptr },
	{ "saved_tag_name", NativeSavedTagName, METH_VARARGS, nullptr },
	{ "rename_saved_tag", NativeRenameSavedTag, METH_VARARGS, nullptr },
	{ "get_history", NativeGetHistory, METH_VARARGS, nullptr },
	{ "send_media", NativeSendMedia, METH_VARARGS, nullptr },
	{ "edit_message", NativeEditMessage, METH_VARARGS, nullptr },
	{ "send_request", NativeSendRequest, METH_VARARGS, nullptr },
	{ "send_raw_request", NativeSendRawRequest, METH_VARARGS, nullptr },
	{ "views_show_sheet", NativeViewsShowSheet, METH_VARARGS, nullptr },
	{ "views_update", NativeViewsUpdate, METH_VARARGS, nullptr },
	{ "views_dismiss_sheet", NativeViewsDismissSheet, METH_VARARGS, nullptr },
	{ "views_render_canvas", NativeViewsRenderCanvas, METH_VARARGS, nullptr },
	{ "views_decode_bitmap", NativeViewsDecodeBitmap, METH_VARARGS, nullptr },
	{ "measure_text", NativeMeasureText, METH_VARARGS, nullptr },
	{ "ui_metrics", NativeUiMetrics, METH_VARARGS, nullptr },
	{ "theme_color", NativeThemeColor, METH_VARARGS, nullptr },
	{ "app_version", NativeAppVersion, METH_VARARGS, nullptr },
	{ "app_version_full", NativeAppVersionFull, METH_VARARGS, nullptr },
	{ "set_ui_override", NativeSetUiOverride, METH_VARARGS, nullptr },
	{ "clear_ui_override", NativeClearUiOverride, METH_VARARGS, nullptr },
	{ nullptr, nullptr, 0, nullptr },
};

PyModuleDef NativeModule = {
	PyModuleDef_HEAD_INIT,
	"_extera",
	nullptr,
	-1,
	NativeMethods,
};

PyObject *InitNativeModule() {
	auto *m = PyModule_Create(&NativeModule);
	if (m) {
		PyModule_AddStringConstant(m, "APP_VERSION", AppVersionStr);
		PyModule_AddIntConstant(m, "APP_VERSION_FULL", AppVersion);
		PyModule_AddIntConstant(m, "sdk_update_ui", 1);
	}
	return m;
}

// The isolated worker leaves main() before Qt, the launcher and client
// settings exist (cExeDir() is still empty there), so its interpreter setup
// must use only the OS and the Python C API: no Qt, no client state.
#ifdef Q_OS_WIN
using WorkerPath = std::wstring;
#define OXD_WORKER_PATH(text) L##text
#else
using WorkerPath = std::string;
#define OXD_WORKER_PATH(text) text
#endif

[[nodiscard]] WorkerPath WorkerExeDir() {
#ifdef Q_OS_WIN
	auto buffer = std::vector<wchar_t>(32768);
	const auto size = GetModuleFileNameW(
		nullptr,
		buffer.data(),
		DWORD(buffer.size()));
	if (!size || size >= buffer.size()) {
		return {};
	}
	auto path = WorkerPath(buffer.data(), size);
	const auto slash = path.find_last_of(L"\\/");
#elif defined(Q_OS_LINUX)
	char buffer[4096];
	const auto size = readlink("/proc/self/exe", buffer, sizeof(buffer) - 1);
	if (size <= 0) {
		return {};
	}
	auto path = WorkerPath(buffer, size_t(size));
	const auto slash = path.find_last_of('/');
#else
	auto path = WorkerPath();
	const auto slash = WorkerPath::npos;
#endif
	return (slash == WorkerPath::npos || slash == 0)
		? WorkerPath()
		: path.substr(0, slash + 1);
}

[[nodiscard]] bool InitWorkerInterpreter(const WorkerPath &exeDir) {
	auto config = PyConfig();
	// Isolated: ignore PYTHON* variables, user site-packages and the cwd.
	PyConfig_InitIsolatedConfig(&config);
	const auto fail = [&](PyStatus status) {
		if (PyStatus_Exception(status)) {
			if (std::fprintf(
					stderr,
					"oxd worker: Python init failed: %s\n",
					status.err_msg ? status.err_msg : "unknown error") < 0) {
				PyConfig_Clear(&config);
				return true;
			}
			PyConfig_Clear(&config);
			return true;
		}
		return false;
	};
	auto toWide = [](const WorkerPath &value) {
#ifdef Q_OS_WIN
		return value;
#else
		auto result = std::wstring();
		if (const auto decoded = Py_DecodeLocale(value.c_str(), nullptr)) {
			result = decoded;
			PyMem_RawFree(decoded);
		}
		return result;
#endif
	};
#ifdef Q_OS_WIN
	const auto runtime = exeDir + L"python\\";
	const auto &home = runtime;
	const auto paths = std::vector<WorkerPath>{
		runtime + L"python311.zip",
		runtime + L"Lib",
		runtime + L"DLLs",
		runtime + L"extera",
		runtime,
	};
#else
	const auto runtime = exeDir + "python/";
	const auto home = exeDir + "python311";
	const auto stdlib = home + "/lib/python3.11";
	const auto paths = std::vector<WorkerPath>{
		home + "/lib/python311.zip",
		stdlib,
		stdlib + "/lib-dynload",
		runtime + "extera",
		runtime,
	};
#endif
	const auto wideHome = toWide(home);
	if (wideHome.empty()
		|| fail(PyConfig_SetString(&config, &config.home, wideHome.c_str()))) {
		return false;
	}
	// The worker sees only its read-only runtime: never user data or
	// plugin folders on sys.path.
	config.module_search_paths_set = 1;
	for (const auto &path : paths) {
		const auto wide = toWide(path);
		if (wide.empty()
			|| fail(PyWideStringList_Append(
				&config.module_search_paths,
				wide.c_str()))) {
			return false;
		}
	}
	config.write_bytecode = 0;
	config.install_signal_handlers = 0;
	config.site_import = 0;
	if (fail(Py_InitializeFromConfig(&config))) {
		return false;
	}
	PyConfig_Clear(&config);
	return true;
}

[[nodiscard]] bool InitInterpreter(const QString &runtime) {
	auto config = PyConfig();
#ifdef Q_OS_WIN
	PyConfig_InitIsolatedConfig(&config);
#else
	PyConfig_InitPythonConfig(&config);
#endif
	const auto finish = [&](PyStatus status) {
		if (PyStatus_Exception(status)) {
			Instance().error = QString::fromUtf8(status.err_msg
				? status.err_msg
				: "Python init failed");
			PyConfig_Clear(&config);
			return false;
		}
		return true;
	};
#ifdef Q_OS_WIN
	const auto home = QDir::toNativeSeparators(runtime).toStdWString();
	if (!finish(PyConfig_SetString(&config, &config.home, home.c_str()))) {
		return false;
	}
	config.module_search_paths_set = 1;
	const auto paths = QStringList{
		runtime + u"python311.zip"_q,
		runtime,
		runtime + u"Lib/site-packages"_q,
		runtime + u"extera"_q,
	};
	for (const auto &path : paths) {
		const auto value = QDir::toNativeSeparators(path).toStdWString();
		if (!finish(PyWideStringList_Append(
				&config.module_search_paths,
				value.c_str()))) {
			return false;
		}
	}
#else
	for (const auto &candidate : {
			cExeDir() + u"../Resources/python311"_q,
			cExeDir() + u"python311"_q }) {
		if (QDir(candidate).exists(u"lib"_q)) {
			const auto home = QDir(candidate).absolutePath().toStdWString();
			if (!finish(PyConfig_SetString(
					&config,
					&config.home,
					home.c_str()))) {
				return false;
			}
			break;
		}
	}
#endif
	config.write_bytecode = 0;
	config.install_signal_handlers = 0;
	if (!finish(Py_InitializeFromConfig(&config))) {
		return false;
	}
	PyConfig_Clear(&config);

#ifndef Q_OS_WIN
	PyObject *sysPath = PySys_GetObject("path");
	if (sysPath && PyList_Check(sysPath)) {
		const auto extraPaths = QStringList{
			runtime + u"extera"_q,
			runtime,
			runtime + u"site-packages"_q,
			DataPath() + u"plugins"_q,
			QStandardPaths::writableLocation(QStandardPaths::AppLocalDataLocation) + u"/python/extera"_q,
			QStandardPaths::writableLocation(QStandardPaths::AppLocalDataLocation) + u"/python"_q,
		};
		for (auto it = extraPaths.rbegin(); it != extraPaths.rend(); ++it) {
			const auto &path = *it;
			const auto uPath = QDir::toNativeSeparators(path).toUtf8();
			if (PyObject *pPath = PyUnicode_FromString(uPath.constData())) {
				PyList_Insert(sysPath, 0, pPath);
				Py_DECREF(pPath);
			}
		}
	}
#endif

	return true;
}

} // namespace

bool Available() {
#ifdef Q_OS_WIN
	return QFile::exists(RuntimePath() + u"python311.dll"_q)
		&& (QFile::exists(RuntimePath() + u"extera/extera_host.py"_q)
			|| QFile::exists(RuntimePath() + u"extera_host.py"_q));
#else // Q_OS_WIN
	return QFile::exists(RuntimePath() + u"extera/extera_host.py"_q)
		|| QFile::exists(RuntimePath() + u"extera_host.py"_q);
#endif // Q_OS_WIN
}

int RunIsolatedWorker() {
        // This entry point is only a CPython host. The Python worker verifies
        // that its OS policy is active before it executes any plugin code.
        // It intentionally does not register `_extera` or expose client APIs.
#ifdef Q_OS_LINUX
        if (!ApplyWorkerResourceLimits() || !InstallWorkerSyscallFilter()) {
                return 77;
        }
#endif // Q_OS_LINUX
        const auto exeDir = WorkerExeDir();
        if (exeDir.empty()) {
                if (std::fprintf(stderr, "oxd worker: executable path is unknown\n") < 0) {
				return 74;
		}
                return 70;
        }
        if (!InitWorkerInterpreter(exeDir)) {
                return 70;
        }
        const auto argv = PyList_New(1);
        if (!argv) {
                PyErr_Print();
                Py_FinalizeEx();
                return 70;
        }
        const auto appArg = PyUnicode_FromString("oxDesktop-plugin-worker");
        if (!appArg) {
                Py_XDECREF(appArg);
                Py_DECREF(argv);
                PyErr_Print();
                Py_FinalizeEx();
                return 70;
        }
        PyList_SET_ITEM(argv, 0, appArg);
        if (PySys_SetObject("argv", argv) != 0) {
                Py_DECREF(argv);
                PyErr_Print();
                Py_FinalizeEx();
                return 70;
        }
        Py_DECREF(argv);
        const auto module = PyImport_ImportModule("isolated_plugin_worker");
        if (!module) {
                PyErr_Print();
                Py_FinalizeEx();
                return 70;
        }
        const auto main = PyObject_GetAttrString(module, "main");
        Py_DECREF(module);
        if (!main || !PyCallable_Check(main)) {
                Py_XDECREF(main);
                PyErr_Print();
                Py_FinalizeEx();
                return 70;
        }
        const auto result = PyObject_CallNoArgs(main);
        Py_DECREF(main);
        int exitCode = 70;
        if (result) {
                const auto code = PyLong_AsLong(result);
                if (!PyErr_Occurred()) {
                        exitCode = int(code);
                }
                Py_DECREF(result);
        }
        if (PyErr_Occurred()) {
                PyErr_Print();
        }
        if (Py_FinalizeEx() < 0 && exitCode == 0) {
                exitCode = 120;
        }
        return exitCode;
}

void StartDeferred();

bool Started() {
	StartDeferred();
	return Instance().started;
}

QString RuntimeError() {
	return Instance().error;
}

void VerifyInstalledPlugins() {
	const auto controller = ActiveController();
	if (!controller) {
		return;
	}
	const auto session = &controller->session();
	for (const auto &entry : Call(u"list"_q, QJsonObject()).toArray()) {
		const auto info = entry.toObject();
		if (info.value(u"trusted"_q).toBool()) {
			continue;
		}
		const auto path = info.value(u"path"_q).toString();
		Extera::PluginTrust::Verify(session, path, [=](bool ok) {
			if (!ok) {
				return;
			}
			Call(u"trust"_q, QJsonObject{ { u"path"_q, path } });
			Call(u"unknown_sources"_q, QJsonObject{
				{ u"enabled"_q, Extera::Bool(u"plugins_unknown_sources"_q) },
			});
			Instance().listChanges.fire({});
		});
	}
}

[[nodiscard]] bool HasInstalledPlugins() {
	auto dir = QDir(DataPath() + u"plugins"_q);
	return dir.exists()
		&& !dir.entryList(QDir::Files | QDir::NoDotAndDotDot)
			.isEmpty();
}

void StartNow();
void ActivatePendingPlugins();

void Start() {
	auto &state = Instance();
	if (state.started || !Extera::Bool(u"plugins_enabled"_q)) {
		return;
	}
	if (!HasInstalledPlugins()) {
		state.deferred = true;
		QTimer::singleShot(5000, qApp, [] { StartDeferred(); });
		return;
	}
	StartNow();
}

void StartDeferred() {
	auto &state = Instance();
	if (!state.deferred || state.started || state.starting) {
		return;
	}
	state.deferred = false;
	if (Extera::Bool(u"plugins_enabled"_q)) {
		StartNow();
	}
}

void StartNow() {
	auto &state = Instance();
	if (state.started || state.starting) {
		return;
	}
	state.starting = true;
	const auto guard = gsl::finally([&] { state.starting = false; });
	if (!Available()) {
		state.error = u"Python runtime not found"_q;
		return;
	}
#ifdef Q_OS_WIN
	const auto dll = QDir::toNativeSeparators(
		RuntimePath() + u"python311.dll"_q).toStdWString();
	if (!LoadLibraryW(dll.c_str())) {
		state.error = u"python311.dll could not be loaded"_q;
		return;
	}
#endif // Q_OS_WIN
	if (PyImport_AppendInittab("_extera", InitNativeModule) == -1) {
		state.error = u"Native module registration failed"_q;
		return;
	}
	if (!InitInterpreter(RuntimePath())) {
		LOG(("Plugins Error: %1").arg(state.error));
		return;
	}
	auto sdk = PyImport_ImportModule("sdk_bootstrap");
	const auto sdkDirectory = (QStandardPaths::writableLocation(
		QStandardPaths::AppLocalDataLocation) + u"/sdk"_q).toUtf8();
	if (sdk) {
		const auto activated = PyObject_CallMethod(
			sdk, "activate", "s", sdkDirectory.constData());
		if (activated) {
			Py_DECREF(activated);
			PyDict_DelItemString(PyImport_GetModuleDict(), "sdk_bootstrap");
			PyErr_Clear();
			Py_DECREF(sdk);
			sdk = PyImport_ImportModule("sdk_bootstrap");
			if (!sdk) {
				PyErr_Clear();
			}
		} else {
			PyErr_Clear();
		}
	} else {
		PyErr_Clear();
	}
	const auto module = PyImport_ImportModule("extera_host");
	if (!module) {
		Py_XDECREF(sdk);
		PyErr_Print();
		state.error = u"extera_host import failed"_q;
		state.mainThread = PyEval_SaveThread();
		return;
	}
	if (sdk) {
		const auto started = PyObject_CallMethod(
			sdk, "start", "s", sdkDirectory.constData());
		if (started) {
			Py_DECREF(started);
		} else {
			PyErr_Clear();
		}
		Py_DECREF(sdk);
	}
	state.dispatch = PyObject_GetAttrString(module, "dispatch");
	Py_DECREF(module);
	state.started = (state.dispatch != nullptr);
	if (state.started) {
		auto *bootstrap = PyImport_ImportModule("sdk_bootstrap");
		if (bootstrap) {
			if (auto *healthy = PyObject_CallMethod(
					bootstrap, "mark_healthy", "s", sdkDirectory.constData())) {
				Py_DECREF(healthy);
			} else {
				PyErr_Clear();
			}
			Py_DECREF(bootstrap);
		} else {
			PyErr_Clear();
		}
	}
	state.mainThread = PyEval_SaveThread();
	if (!state.started) {
		return;
	}
	NotifySdkUpdate();
	QDir().mkpath(DataPath() + u"plugins"_q);
	const auto hadHangMarker = QFile::exists(HangMarkerPath());
	const auto hadPluginCallMarker = QFile::exists(PluginCallMarkerPath());
	auto interruptedMethod = QString();
	if (hadPluginCallMarker) {
		auto marker = QFile(PluginCallMarkerPath());
		if (marker.open(QIODevice::ReadOnly)) {
			interruptedMethod = QString::fromUtf8(marker.readAll()).left(64);
		}
	}
	QFile::remove(HangMarkerPath());
	QFile::remove(PluginCallMarkerPath());
	if (hadHangMarker) {
		EnterAutoSafeMode(true);
	} else if (hadPluginCallMarker) {
		// A Python call was still on the stack when the previous process died.
		// This also catches immediate native stack overflows that finish before
		// the hang watchdog can write its marker.
		LOG(("Plugins Error: previous process ended during Python call '%1'")
			.arg(interruptedMethod.isEmpty()
				? u"unknown"_q
				: interruptedMethod));
		EnterAutoSafeMode(false);
	}
	if (QFile::exists(StartMarkerPath())
		&& !Extera::Bool(u"plugins_safe_mode"_q)
		&& !Extera::Bool(u"plugins_no_auto_safe"_q)) {
		Extera::Config::Instance().setBool(u"plugins_safe_mode"_q, true);
		Extera::Config::Instance().saveNow();
		ShowAutoSafeModeBox();
	}
	{
		auto marker = QFile(StartMarkerPath());
		if (marker.open(QIODevice::WriteOnly)) {
			marker.write("1");
		}
	}
	base::call_delayed(30000, [] {
		QFile::remove(StartMarkerPath());
	});
	// Before "init": loading the plugins is where a broken one hangs.
	StartWatchdog();
	Call(u"init"_q, QJsonObject{
		{ u"plugins"_q, DataPath() + u"plugins"_q },
		{ u"settings"_q, DataPath() + u"settings"_q },
		{ u"lang"_q, PythonLanguageCode() },
		{ u"safe_mode"_q, Extera::Bool(u"plugins_safe_mode"_q) },
		{ u"unknown_sources"_q, Extera::Bool(u"plugins_unknown_sources"_q) },
		{ u"auto_isolation"_q, Extera::Bool(u"plugins_auto_isolation_v2"_q, false) },
		{ u"deferred"_q, true },
	});
	Lang::GetInstance().idChanges() | rpl::on_next([=](const QString&) {
		Call(u"language_changed"_q, QJsonObject{
			{ u"lang"_q, PythonLanguageCode() },
		});
	}, state.lifetime);
	ActivatePendingPlugins();
	Extera::Config::Instance().boolChanges(
		u"plugins_safe_mode"_q
	) | rpl::on_next([](bool enabled) {
		Call(u"safe_mode"_q, QJsonObject{ { u"enabled"_q, enabled } });
		Instance().listChanges.fire({});
	}, state.lifetime);
	Extera::Config::Instance().boolChanges(
		u"plugins_unknown_sources"_q
	) | rpl::on_next([](bool enabled) {
		Call(u"unknown_sources"_q, QJsonObject{ { u"enabled"_q, enabled } });
		Instance().listChanges.fire({});
	}, state.lifetime);
	Extera::Config::Instance().boolChanges(
		u"plugins_auto_isolation_v2"_q
	) | rpl::on_next([](bool enabled) {
		Call(u"auto_isolation"_q, QJsonObject{ { u"enabled"_q, enabled } });
		Instance().listChanges.fire({});
	}, state.lifetime);
	base::call_delayed(15000, [] {
		VerifyInstalledPlugins();
	});
	state.listChanges.fire({});
}

// Plugins start one per event-loop turn on the UI thread (plugin code may
// touch Qt, so not a worker thread), which lets the window repaint between two
// slow plugins instead of freezing for the whole sequence.
void ActivatePendingPlugins() {
	if (!Instance().started) {
		return;
	}
	const auto result = Call(u"activate_next"_q, QJsonObject());
	const auto remaining = result.toObject().value(u"remaining"_q).toInt(0);
	Instance().listChanges.fire({});
	if (remaining > 0) {
		base::call_delayed(1, [] { ActivatePendingPlugins(); });
		return;
	}
	Call(u"event"_q, QJsonObject{
		{ u"type"_q, u"app"_q },
		{ u"name"_q, u"app_start"_q },
	});
}

void Shutdown() {
	auto &state = Instance();
	if (!state.started) {
		return;
	}
	// Do not enter Python from Application::~Application. A plugin callback can
	// block the UI, and acquiring the GIL can also wait on a plugin-owned thread.
	// The interpreter is not finalized here; the process is exiting, so plugin
	// instances are discarded after native dispatch is disabled below.
	WatchdogRunning = false;
	state.started = false;
	QFile::remove(StartMarkerPath());
	QMutexLocker lock(&PluginCallMarkerMutex);
	if (!PluginCallsInFlight.load()) {
		QFile::remove(PluginCallMarkerPath());
	}
}

QJsonValue Call(const QString &method, const QJsonObject &args) {
	auto &state = Instance();
	if (!state.started) {
		// Explicit calls (plugin settings, install, metadata) come from
		// the user: start a deferred runtime for them. Event hooks check
		// `started` themselves and never wake it up.
		StartDeferred();
		if (!state.started) {
			return QJsonValue();
		}
	}
	const auto payload = QJsonDocument(args).toJson(QJsonDocument::Compact);
	auto response = QString();
	{
		QMutexLocker lock(&PluginCallMarkerMutex);
		if (!PluginCallsInFlight.fetch_add(1)) {
			auto marker = QFile(PluginCallMarkerPath());
			if (marker.open(QIODevice::WriteOnly | QIODevice::Truncate)) {
				marker.write(method.toUtf8());
			}
		}
	}
	const auto callMarker = gsl::finally([=] {
		QMutexLocker lock(&PluginCallMarkerMutex);
		if (PluginCallsInFlight.fetch_sub(1) == 1) {
			QFile::remove(PluginCallMarkerPath());
		}
	});
	const auto outer = (CallStarted.load() == 0);
	if (outer) {
		CallStarted = crl::now();
	}
	{
		auto gil = Gil();
		const auto result = PyObject_CallFunction(
			state.dispatch,
			"ss",
			method.toUtf8().constData(),
			payload.constData());
		if (result) {
			response = FromPy(result);
			Py_DECREF(result);
		} else {
			PyErr_Print();
		}
	}
	if (outer) {
		CallStarted = 0;
		if (HangReported.exchange(false)) {
			QFile::remove(HangMarkerPath());
			LOG(("Plugins Error: %1 blocked the interface").arg(method));
			EnterAutoSafeMode(true);
		}
	}
	if (response.isEmpty()) {
		return QJsonValue();
	}
	const auto object = QJsonDocument::fromJson(response.toUtf8()).object();
	if (!object.value(u"ok"_q).toBool()) {
		LOG(("Plugins Error: %1 failed: %2"
			).arg(method
			).arg(object.value(u"error"_q).toString()));
		return QJsonValue();
	}
	return object.value(u"result"_q);
}

bool Bypassing() {
	return BypassFlag;
}

int64 DialogId(not_null<PeerData*> peer) {
	if (const auto user = peer->asUser()) {
		return int64(peerToUser(user->id).bare);
	} else if (const auto chat = peer->asChat()) {
		return -int64(peerToChat(chat->id).bare);
	} else if (const auto channel = peer->asChannel()) {
		return -int64(peerToChannel(channel->id).bare);
	}
	return 0;
}

bool IsTrustedSource(not_null<PeerData*> peer) {
	const auto channel = peer->asChannel();
	if (!channel) {
		return false;
	}
	const auto bare = uint64(peerToChannel(channel->id).bare);
	return ranges::contains(Extera::PluginTrust::TrustedChannels(), bare);
}

SendResult OnSendMessage(
		not_null<History*> history,
		const QString &text,
		int64 replyTo) {
	if (!Instance().started || BypassFlag) {
		return {};
	}
	const auto dialog = DialogId(history->peer);
	CurrentDialog = dialog;
	const auto result = Call(u"send_hook"_q, QJsonObject{
		{ u"peer"_q, double(dialog) },
		{ u"text"_q, text },
		{ u"reply_to"_q, double(replyTo) },
	}).toObject();
	const auto strategy = result.value(u"strategy"_q).toString();
	if (strategy == u"cancel"_q) {
		return { SendStrategy::Cancel };
	} else if (strategy == u"modify"_q) {
		return {
			SendStrategy::Modify,
			result.value(u"text"_q).toString(),
			EntitiesFromJsonArray(result.value(u"entities"_q).toArray()),
			result.value(u"quote"_q).toBool(),
		};
	}
	return {};
}

std::vector<MenuItem> MenuItems(const QString &type) {
	auto result = std::vector<MenuItem>();
	const auto list = Call(u"menu_list"_q, QJsonObject{
		{ u"type"_q, type },
	}).toArray();
	for (const auto &value : list) {
		const auto entry = value.toObject();
		result.push_back({
			entry.value(u"id"_q).toString(),
			entry.value(u"text"_q).toString(),
		});
	}
	return result;
}

void ClickMenuItem(const QString &id, QJsonObject context) {
	if (context.contains(u"peer"_q)) {
		CurrentDialog = int64(context.value(u"peer"_q).toDouble());
	}
	Call(u"menu_click"_q, QJsonObject{
		{ u"id"_q, id },
		{ u"context"_q, context },
	});
}

rpl::producer<> listChanges() {
	return Instance().listChanges.events();
}

QJsonObject SdkStatus() {
	return Instance().sdkStatus;
}

rpl::producer<> sdkChanges() {
	return Instance().sdkChanges.events();
}

rpl::producer<QString> settingsChanges() {
	return Instance().settingsChanges.events();
}

void notifyListChanged() {
	crl::on_main([] {
		Instance().listChanges.fire({});
	});
}

[[nodiscard]] QFileInfoList ExportableFiles() {
	return QDir(DataPath() + u"plugins"_q).entryInfoList(
		{
			u"*.plugin"_q,
			u"*.py"_q,
			u"*.elyx"_q,
			u"*.eaf"_q,
			u"*.elyx.zip"_q,
			u"*.eaf.zip"_q,
		},
		QDir::Files);
}

int ExportableCount() {
	return int(ExportableFiles().size());
}

int ExportAll(const QString &folder) {
	if (folder.isEmpty() || !QDir(folder).exists()) {
		return 0;
	}
	auto count = 0;
	for (const auto &info : ExportableFiles()) {
		const auto target = QDir(folder).filePath(info.fileName());
		QFile::remove(target);
		if (QFile::copy(info.absoluteFilePath(), target)) {
			++count;
		}
	}
	return count;
}

[[nodiscard]] QJsonObject MessageToJson(not_null<HistoryItem*> item) {
	const auto peer = item->history()->peer;
	const auto from = item->from();
	return QJsonObject{
		{ u"id"_q, double(item->id.bare) },
		{ u"dialog_id"_q, double(DialogId(peer)) },
		{ u"out"_q, item->out() },
		{ u"date"_q, double(item->date()) },
		{ u"sender_id"_q, double(from ? DialogId(from) : 0) },
		{ u"text"_q, item->originalText().text },
	};
}

[[nodiscard]] bool AnyPluginActive() {
	auto &state = Instance();
	const auto now = crl::now();
	if (!state.activeCheckedAt || now - state.activeCheckedAt > 2000) {
		state.activeCheckedAt = now;
		const auto value = Call(u"active_count"_q, QJsonObject());
		// Unknown answer (older host, error): keep delivering events.
		state.anyActive = value.isDouble() ? (value.toInt() > 0) : true;
	}
	return state.anyActive;
}

std::vector<TableRow> CollectTableRows(
		const QString &screen,
		const QJsonObject &args) {
	auto &state = Instance();
	if (!state.started || state.eventInFlight || !AnyPluginActive()) {
		return {};
	}
	auto request = args;
	request.insert(u"screen"_q, screen);
	state.eventInFlight = true;
	const auto value = Call(u"table_rows"_q, request);
	state.eventInFlight = false;
	auto result = std::vector<TableRow>();
	for (const auto &entry : value.toArray()) {
		const auto row = entry.toObject();
		const auto label = row.value(u"label"_q).toString().left(64);
		const auto text = row.value(u"value"_q).toString().left(256);
		if (label.isEmpty() && text.isEmpty()) {
			continue;
		}
		result.push_back({
			.label = label,
			.value = text,
			.button = row.value(u"button"_q).toString().left(32),
			.token = row.value(u"token"_q).toString(),
		});
		if (result.size() >= 8) {
			break;
		}
	}
	return result;
}

QJsonObject ProfileRowStyle(int64 dialog, int position) {
	auto &state = Instance();
	if (!state.started || state.eventInFlight || !AnyPluginActive()) {
		return {};
	}
	state.eventInFlight = true;
	const auto value = Call(u"profile_row_style"_q, QJsonObject{
		{ u"dialog"_q, QString::number(dialog) },
		{ u"position"_q, position },
	});
	state.eventInFlight = false;
	return value.toObject();
}

void ClickTableRow(const QString &token) {
	if (token.isEmpty() || !Instance().started) {
		return;
	}
	Call(u"table_row_click"_q, QJsonObject{ { u"token"_q, token } });
}

void NotifyNewMessage(not_null<HistoryItem*> item) {
	auto &state = Instance();
	if (!state.started || state.eventInFlight || !AnyPluginActive()) {
		return;
	}
	const auto json = MessageToJson(item);
	state.recent.push_back(json);
	while (state.recent.size() > 500) {
		state.recent.pop_front();
	}
	state.eventInFlight = true;
	Call(u"event"_q, QJsonObject{
		{ u"type"_q, u"update"_q },
		{ u"name"_q, u"updateNewMessage"_q },
		{ u"account"_q, 0 },
		{ u"update"_q, json },
	});
	state.eventInFlight = false;
}

void NotifyChatScreen(int64 dialog) {
	const auto previous = CurrentDialog.exchange(dialog);
	auto &state = Instance();
	if (previous == dialog || !state.started || state.eventInFlight) {
		return;
	}
	state.eventInFlight = true;
	Call(u"event"_q, QJsonObject{
		{ u"type"_q, u"screen"_q },
		{ u"screen"_q, u"chat"_q },
		{ u"dialog_id"_q, double(dialog) },
	});
	state.eventInFlight = false;
}

void NotifyProfileScreen(int64 dialog, bool open) {
	auto &state = Instance();
	if (!dialog || !state.started || state.eventInFlight) {
		return;
	}
	state.eventInFlight = true;
	Call(u"event"_q, QJsonObject{
		{ u"type"_q, u"screen"_q },
		{ u"screen"_q, open ? u"profile"_q : u"profile_close"_q },
		{ u"dialog_id"_q, double(dialog) },
	});
	state.eventInFlight = false;
}

QByteArray TransformPluginData(
		const QString &type,
		int64 dialog,
		const QByteArray &data) {
	auto &state = Instance();
	if (!state.started || state.eventInFlight || !AnyPluginActive()) {
		return data;
	}
	state.eventInFlight = true;
	const auto result = Call(u"event"_q, QJsonObject{
		{ u"type"_q, type },
		{ u"dialog_id"_q, double(dialog) },
		{ u"data"_q, QString::fromLatin1(data.toBase64()) },
	}).toString().toLatin1();
	state.eventInFlight = false;
	const auto decoded = QByteArray::fromBase64Encoding(result);
	return decoded && !decoded.decoded.isEmpty() ? decoded.decoded : data;
}

QJsonObject NotifyGiftAction(int64 dialog, const QJsonObject &action) {
	auto &state = Instance();
	if (!state.started || state.eventInFlight || !AnyPluginActive()) {
		return {};
	}
	state.eventInFlight = true;
	auto args = action;
	args.insert(u"type"_q, u"gift_action"_q);
	args.insert(u"dialog_id"_q, double(dialog));
	const auto result = Call(u"event"_q, args);
	state.eventInFlight = false;
	return result.toObject();
}

QJsonObject NotifyChatInput(
		int64 dialog,
		const QString &method,
		const QString &phase,
		const QString &text) {
	auto &state = Instance();
	if (!ChatInputEvents || !state.started || state.eventInFlight || !AnyPluginActive()) {
		return {};
	}
	state.eventInFlight = true;
	const auto result = Call(u"event"_q, QJsonObject{
		{ u"type"_q, u"chat_input"_q },
		{ u"dialog_id"_q, double(dialog) },
		{ u"method"_q, method },
		{ u"phase"_q, phase },
		{ u"text"_q, text },
	});
	state.eventInFlight = false;
	return result.toObject();
}

void NotifyAppEvent(const QString &name) {
	auto &state = Instance();
	if (!state.started || state.eventInFlight) {
		return;
	}
	state.eventInFlight = true;
	Call(u"event"_q, QJsonObject{
		{ u"type"_q, u"app"_q },
		{ u"name"_q, name },
	});
	state.eventInFlight = false;
}

bool InterceptLocalUrl(const QString &url) {
	auto &state = Instance();
	if (!state.started || state.intentInFlight) {
		return false;
	}
	const auto parsed = QUrl(url);
	auto query = QJsonObject();
	const auto items = QUrlQuery(parsed).queryItems();
	for (const auto &[key, value] : items) {
		query.insert(key, value);
	}
	state.intentInFlight = true;
	const auto blocked = Call(u"event"_q, QJsonObject{
		{ u"type"_q, u"intent"_q },
		{ u"before"_q, true },
		{ u"context"_q, QJsonObject{
			{ u"url"_q, url },
			{ u"scheme"_q, parsed.scheme() },
			{ u"host"_q, parsed.host() },
			{ u"path"_q, parsed.path() },
			{ u"query_args"_q, query },
		} },
	}).toBool();
	state.intentInFlight = false;
	return blocked;
}

void SetUiOverride(
		const QString &pluginId,
		const QString &target,
		const UiOverride &props) {
	if (pluginId.isEmpty() || target.isEmpty()) {
		return;
	}
	QMutexLocker lock(&gUiOverridesMutex);
	gUiOverrides[pluginId][target] = props;
	gHasUiOverrides = true;
}

void ClearUiOverrides(const UiOverrideSelector &selector) {
	const auto &pluginId = selector.pluginId;
	const auto &target = selector.target;
	QMutexLocker lock(&gUiOverridesMutex);
	if (target.isEmpty()) {
		gUiOverrides.remove(pluginId);
	} else if (auto it = gUiOverrides.find(pluginId)
		; it != end(gUiOverrides)) {
		it->second.remove(target);
		if (it->second.empty()) {
			gUiOverrides.erase(it);
		}
	}
	gHasUiOverrides = !gUiOverrides.empty();
}

std::optional<UiOverride> GetUiOverride(const QString &target) {
	if (!gHasUiOverrides) {
		return std::nullopt;
	}
	QMutexLocker lock(&gUiOverridesMutex);
	for (const auto &[pluginId, targets] : gUiOverrides) {
		if (const auto it = targets.find(target); it != end(targets)) {
			return it->second;
		}
	}
	return std::nullopt;
}

} // namespace Extera::Plugins
