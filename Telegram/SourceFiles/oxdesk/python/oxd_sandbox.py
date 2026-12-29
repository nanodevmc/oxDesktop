"""
oxDesktop's best-effort in-process plugin guards.
These Python audit hooks restrict selected API paths, but do not provide
OS-level isolation or a security boundary against arbitrary plugin code.
"""

import oxd_i18n
import ipaddress
import json
import re
import locale
import os
import sys
import threading
import time
import urllib.parse


def install(host, plugins_dir, settings_dir, files_dir, deps_dir, interactive=True, language=None):
    if getattr(host, "_oxd_sandbox_installed", False):
        return
    host._oxd_sandbox_installed = True

    norm = os.path.normcase
    sep = os.sep

    def absolute(path):
        try:
            # realpath: a symlink must not hide the real target
            return norm(os.path.realpath(path))
        except Exception:
            return None

    def inside(path, root):
        return path == root or path.startswith(root.rstrip(sep) + sep)

    home = absolute(os.path.expanduser("~"))
    plugins_root = absolute(plugins_dir)
    settings_root = absolute(settings_dir)
    files_root = absolute(files_dir)
    tdata_root = os.path.dirname(files_root) if os.path.basename(files_root) == "plugins" else files_root
    sdk_root = absolute(os.path.dirname(os.path.abspath(__file__)))
    # Frame file names are lexical paths, so frames are matched against
    # lexical (non-realpath) roots; file arguments are matched on realpaths.
    sdk_lex = norm(os.path.dirname(os.path.abspath(__file__)))
    plugins_lex = norm(os.path.abspath(plugins_dir))
    runtime_root = absolute(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    executable = sys.executable or ""
    if executable and (sys.platform == "win32"
                       or os.path.basename(executable).lower().startswith(("telegram", "oxdesktop"))):
        app_root = absolute(os.path.dirname(executable))
    else:
        app_root = absolute(os.path.dirname(runtime_root))
    deps_root = absolute(deps_dir)
    read_roots = tuple(r for r in {
        absolute(sys.prefix), absolute(sys.base_prefix), sdk_root, deps_root, runtime_root,
        absolute(os.path.join(app_root, "python")), absolute(os.path.join(app_root, "python311")),
    } if r)
    shared_rw = tuple(r for r in (
        absolute(os.path.join(files_root, "plugin_cache")),
        absolute(os.path.join(files_root, "plugin_images")),
        absolute(os.path.join(files_root, "plugin_videos")),
        absolute(os.path.join(files_root, "plugin_audios")),
        absolute(os.path.join(files_root, "plugin_documents")),
        absolute(os.path.join(files_root, "plugin_tmp")),
    ) if r)
    tmp_root = absolute(os.path.join(files_root, "plugin_tmp"))
    try:
        os.makedirs(tmp_root, exist_ok=True)
    except Exception:
        pass

    sensitive_names = (
        "tdata", "telegram desktop", "ayugram", "oxdesktop", "exdesktop", ".ssh", ".gnupg", ".aws",
        "google\\chrome", "google/chrome", "chromium", "microsoft\\edge", "microsoft/edge",
        "bravesoftware", "yandex\\yandexbrowser", "opera software", "vivaldi", "mozilla",
        "discord", "exodus", "electrum", "atomic", "ethereum", "bitcoin", "monero",
        "metamask", "trust wallet", "ledger live", "keepass", "1password", "bitwarden",
        "microsoft\\credentials", "microsoft\\protect", "microsoft\\vault", "steam\\config",
        "filezilla", "winscp", "putty", "openvpn", "wireguard",
    )
    user_roots = tuple(r for r in (
        absolute(os.path.join(home, "Desktop")), absolute(os.path.join(home, "Downloads")),
        absolute(os.path.join(home, "Documents")), absolute(os.path.join(home, "Pictures")),
        absolute(os.path.join(home, "Music")), absolute(os.path.join(home, "Videos")),
        absolute(os.path.join(home, "OneDrive")),
    ) if r)

    state_path = os.path.join(settings_dir, "_sandbox.json")
    try:
        with open(state_path, encoding="utf-8") as f:
            stored = json.load(f)
    except Exception:
        stored = {}
    paths_allowed = {k: set(v) for k, v in (stored.get("paths") or {}).items()}
    files_granted = {}
    net_rules = {k: dict(v) for k, v in (stored.get("net") or {}).items()}
    # plugin id -> {kind: token}; a token ties the answer to what was approved
    # (the file hash, the package list), so a changed plugin asks again.
    consents = {k: dict(v) for k, v in (stored.get("consent") or {}).items()}
    once = set()
    pending = {}
    recent_dns = threading.local()
    guard = threading.local()
    toasts = {}
    file_to_id = {}
    lock = threading.RLock()

    def normalize_language(value):
        value = str(value or "").strip().lower().replace("_", "-").split("-", 1)[0]
        aliases = {
            "russian": "ru", "ukrainian": "uk", "belarusian": "be",
            "kazakh": "ru", "kk": "ru", "english": "en", "spanish": "es",
            "german": "de", "french": "fr", "italian": "it",
            "portuguese": "pt", "turkish": "tr", "polish": "pl",
        }
        return aliases.get(value, value)

    fallback_language = normalize_language(language)
    # User-visible texts: langs/oxdesktop_python_*.strings (oxd_i18n).


    def language_code():
        current = ""
        try:
            import oxd_java
            # Use the app-selected language when present. `language()` falls
            # back to the machine locale, which must not override the client
            # language passed to this sandbox during startup.
            current = getattr(oxd_java, "_language", None) or ""
        except Exception:
            pass
        candidates = [current, fallback_language]
        try:
            current = locale.getlocale()[0] or ""
        except Exception:
            current = ""
        candidates.append(current)
        if not current:
            try:
                import oxd_java
                current = oxd_java.language() or ""
            except Exception:
                current = ""
        candidates.append(current)
        for candidate in candidates:
            code = normalize_language(candidate)
            if code and oxd_i18n.has_language(code):
                return code
        return "en"

    def text(key, **kwargs):
        return oxd_i18n.tr("ox_py_sandbox_" + key, language_code(), **kwargs)

    def native():
        return sys.modules.get("_extera")

    def plugin_name(plugin_id):
        record = getattr(host, "_records", {}).get(plugin_id)
        if record is not None:
            return str(record.meta.get("name") or plugin_id)
        return str(plugin_id)

    def save_state():
        data = {
            "paths": {k: sorted(v) for k, v in paths_allowed.items()},
            "net": net_rules,
            "consent": consents,
        }
        try:
            guard.active = True
            os.makedirs(settings_dir, exist_ok=True)
            with open(state_path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False)
        except Exception:
            pass
        finally:
            guard.active = False

    def log(message):
        try:
            guard.active = True
            host.log("[in-process plugin guards] " + message)
        finally:
            guard.active = False

    def toast(plugin_id, key, **kwargs):
        stamp = (plugin_id, key)
        now = time.time()
        if now - toasts.get(stamp, 0) < 30:
            return
        toasts[stamp] = now
        message = text(key, name=plugin_name(plugin_id), **kwargs)
        mod = native()
        if mod is None:
            return
        try:
            guard.active = True
            mod.toast(message)
        except Exception:
            pass
        finally:
            guard.active = False

    elyx_root = absolute(os.path.join(plugins_dir, "ElyxPlugins"))

    def plugin_of(path):
        path = norm(path)
        if path in file_to_id:
            return file_to_id[path]
        if inside(path, elyx_root):
            rest = path[len(elyx_root):].strip(sep).split(sep)
            for record in list(getattr(host, "_records", {}).values()):
                if norm(record.id) == rest[0]:
                    file_to_id[path] = record.id
                    return record.id
        for record in list(getattr(host, "_records", {}).values()):
            file_to_id[norm(os.path.abspath(record.path))] = record.id
        if path not in file_to_id:
            stem = os.path.splitext(os.path.basename(path))[0]
            file_to_id[path] = stem
        return file_to_id[path]

    stdlib_roots = tuple(r for r in {
        absolute(os.path.join(sys.base_prefix, "Lib")), absolute(os.path.join(sys.prefix, "Lib")),
        absolute(os.path.join(sys.base_prefix, "python311.zip")),
        absolute(os.path.dirname(getattr(os, "__file__", None) or sys.executable or sys.base_prefix)),
    } | {absolute(p) for p in sys.path if isinstance(p, str) and p.lower().endswith(".zip")} if r)
    internal_sdk = {
        "plugin_settings.py", "extera_host.py", "base_plugin.py", "requirements_installer.py",
        "tl_runtime.py", "metadata_parser.py", "capability_scan.py", "plugin_guard.py",
        "_compat.py", "oxd_sandbox.py", "lifecycle.py",
    }

    host_wrappers = {
        "_sandboxed_open", "_sandboxed_system", "_sandboxed_os_popen", "_sandboxed_remove",
        "__init__", "_sandboxed_sqlite_connect", "_sandboxed_crypt_unprotect",
    }

    tagged_threads = {}

    def thread_tag():
        try:
            tag = getattr(threading.current_thread(), "_oxd_plugin", None)
            return tag or tagged_threads.get(threading.get_ident())
        except Exception:
            return None

    def caller(depth=2):
        frame = sys._getframe(depth)
        importing = False
        plugin_id = None
        first = None
        while frame is not None:
            name = frame.f_code.co_filename
            if name.startswith("<frozen importlib"):
                importing = True
            elif name and not name.startswith("<"):
                path = norm(name)
                base = os.path.basename(path)
                transparent = path.startswith(sdk_lex) and (
                    base == "oxd_runtime.py"
                    # Forwarding wrappers in extera_host only call the original
                    # function: the real caller is the frame above them.
                    or (base == "extera_host.py" and frame.f_code.co_name in host_wrappers
                        and frame.f_code.co_name != "__init__")
                    or (base == "extera_host.py" and frame.f_code.co_name == "__init__"
                        and frame.f_locals.get("self").__class__.__name__ == "_SandboxedPopen"))
                if first is None and not transparent and not any(path.startswith(root) for root in stdlib_roots):
                    first = path
                if plugin_id is None and path.startswith(plugins_lex):
                    plugin_id = plugin_of(name)
            frame = frame.f_back
        if plugin_id is None and first is None:
            # Nothing but stdlib on the stack: a thread a plugin started with a
            # stdlib target (Thread(target=os.system)). Inherit its owner.
            plugin_id = thread_tag()
        if plugin_id is not None and first is not None and first.startswith(sdk_lex) \
                and os.path.basename(first) in internal_sdk:
            return None, importing
        return plugin_id, importing

    def plugin_in_stack():
        """True if any plugin code is on this thread's stack (host-only guard)."""
        frame = sys._getframe(1)
        while frame is not None:
            name = frame.f_code.co_filename
            if name and not name.startswith("<") and norm(name).startswith(plugins_lex):
                return True
            frame = frame.f_back
        return thread_tag() is not None

    def origin():
        frame = sys._getframe(2)
        chain = []
        while frame is not None and len(chain) < 6:
            name = frame.f_code.co_filename
            if name and not name.startswith("<"):
                path = norm(name)
                if not any(path.startswith(root) for root in stdlib_roots):
                    chain.append("%s:%d" % (os.path.basename(name), frame.f_lineno))
            frame = frame.f_back
        return " < ".join(chain)

    def own_paths(plugin_id):
        return (
            absolute(os.path.join(plugins_dir, ".data", plugin_id)),
            absolute(os.path.join(plugins_dir, ".cache", plugin_id)),
        )

    def owned_name(plugin_id, name):
        key = re.sub(r"[^a-z0-9]", "", str(plugin_id).lower())
        flat = re.sub(r"[^a-z0-9]", "", name.lower())
        return len(key) >= 3 and key in flat

    source_exts = (".plugin", ".py", ".elyx", ".eaf", ".zip")

    def classify(plugin_id, raw, write, importing, listing=False, mkdir=False):
        if isinstance(raw, int):
            return "allow"
        if isinstance(raw, bytes):
            try:
                raw = raw.decode("utf-8", "replace")
            except Exception:
                return "allow"
        try:
            raw = os.fspath(raw)
        except Exception:
            return "allow"
        path = absolute(raw)
        if not path:
            return "allow"
        if os.path.basename(path).lower() in ("nul", "con") or path == absolute(os.devnull):
            return "allow"
        for root in own_paths(plugin_id) + shared_rw:
            if root and (inside(path, root) or inside(root, path)):
                # An ancestor of an allowed root is only passable for mkdir
                # (creating the folder chain); otherwise it exposed tdata/home.
                if inside(path, root) or (mkdir and not os.path.isfile(path)):
                    return "allow"
        if inside(path, settings_root):
            return "hard"
        if inside(path, plugins_root):
            record = getattr(host, "_records", {}).get(plugin_id)
            if record is not None and absolute(record.path) == path:
                return "hard" if write else "allow"
            if not write and importing:
                return "allow"
            rest = path[len(plugins_root):].strip(sep).split(sep)
            if not rest or not rest[0]:
                return "allow" if listing else "hard"
            head = rest[0]
            if head in (".data", ".cache", "elyxplugins"):
                if len(rest) == 1:
                    return "allow" if listing or not write else "hard"
                return "allow" if rest[1] == norm(plugin_id) else "hard"
            if head.endswith(source_exts):
                return "hard"
            return "allow"
        if inside(path, files_root):
            rest = path[len(files_root):].strip(sep).split(sep)
            if rest and rest[0] and owned_name(plugin_id, rest[0]):
                return "allow"
        if home and inside(path, home):
            rest = path[len(home):].strip(sep).split(sep)
            if rest and rest[0].startswith(".") and owned_name(plugin_id, rest[0]):
                return "allow"
        if listing and (inside(path, app_root) or path == absolute(os.getcwd())):
            return "allow"
        if not write:
            for root in read_roots:
                if inside(path, root):
                    return "allow"
        if inside(path, settings_root) or inside(path, tdata_root) or inside(path, files_root):
            return "hard"
        if inside(path, app_root):
            return "hard" if write else "user"
        lowered = path.lower()
        if any(name in lowered for name in sensitive_names):
            return "hard"
        return "user"

    def folder_key(path):
        path = absolute(os.fspath(path) if not isinstance(path, bytes) else path.decode("utf-8", "replace"))
        for root in user_roots:
            if inside(path, root):
                rest = path[len(root):].strip(sep)
                first = rest.split(sep)[0] if rest else ""
                return os.path.join(root, first) if first and os.path.isdir(os.path.join(root, first)) else root
        parent = path if os.path.isdir(path) else os.path.dirname(path)
        return parent

    def path_allowed(plugin_id, path):
        key = absolute(path)
        if key in files_granted.get(plugin_id, ()):
            return True
        for folder in paths_allowed.get(plugin_id, ()):
            if inside(key, folder):
                return True
        return False

    def ask(kind, plugin_id, target, on_answer, buttons):
        token = (kind, plugin_id, target)
        with lock:
            if token in pending:
                return pending[token]
            event = threading.Event()
            pending[token] = event
        if not interactive:
            on_answer("deny")
            with lock:
                pending.pop(token, None)
            event.set()
            return event

        def show():
            try:
                guard.active = True
                import ui.alert as alert
                builder = alert.AlertDialogBuilder(None)
                builder._oxd_extra = {"kind": kind, "plugin": plugin_id, "target": target}
                if kind == "net":
                    builder.set_title(text("net_title"))
                    builder.set_message(text("net_text", name=plugin_name(plugin_id), target=target))
                elif kind in ("inproc", "deps"):
                    builder.set_title(text(kind + "_title"))
                    builder.set_message(text(kind + "_text", name=plugin_name(plugin_id), target=target))
                else:
                    builder.set_title(text("path_title"))
                    builder.set_message(text("path_text", name=plugin_name(plugin_id), target=target))

                def finish(answer):
                    def run(*_):
                        if caller()[0] is not None:
                            return
                        on_answer(answer)
                        with lock:
                            pending.pop(token, None)
                        event.set()
                    return run

                for label, answer, slot in buttons:
                    if slot == "positive":
                        builder.set_positive_button(label, finish(answer))
                    elif slot == "neutral":
                        builder.set_neutral_button(label, finish(answer))
                    else:
                        builder.set_negative_button(label, finish(answer))
                builder.set_on_dismiss_listener(finish("dismiss"))
                builder.show()
            except Exception as e:
                log("prompt failed: %r" % e)
                with lock:
                    pending.pop(token, None)
                event.set()
            finally:
                guard.active = False

        mod = native()
        try:
            guard.active = True
            if mod is not None and hasattr(mod, "run_on_main"):
                mod.run_on_main(show, 0)
            else:
                show()
        finally:
            guard.active = False
        return event

    def wait_answer(event):
        if threading.current_thread() is threading.main_thread():
            return
        event.wait(120)

    def check_path(plugin_id, raw, write, importing, listing=False, mkdir=False):
        verdict = classify(plugin_id, raw, write, importing, listing, mkdir)
        if verdict == "allow":
            return
        if verdict == "hard":
            log("%s: protected path %r from %s" % (plugin_id, raw, origin()))
            toast(plugin_id, "hard")
            raise PermissionError(text("security_path", path=raw))
        if path_allowed(plugin_id, raw):
            return
        folder = folder_key(raw)

        def answer(value):
            if value == "allow":
                with lock:
                    paths_allowed.setdefault(plugin_id, set()).add(absolute(folder))
                save_state()

        event = ask("path", plugin_id, folder, answer, (
            (text("path_allow"), "allow", "positive"),
            (text("deny"), "deny", "negative"),
        ))
        wait_answer(event)
        if path_allowed(plugin_id, raw):
            return
        log("%s: path denied %r" % (plugin_id, raw))
        raise PermissionError(text("security_path_denied", path=folder))

    def is_local_host(host_name):
        name = str(host_name or "").strip("[]").lower()
        if name in ("localhost", ""):
            return True
        try:
            return ipaddress.ip_address(name).is_loopback
        except ValueError:
            return False

    shared_hosting_suffixes = frozenset((
        "github.io", "gitlab.io", "pages.dev", "workers.dev", "vercel.app", "netlify.app",
        "herokuapp.com", "blogspot.com", "cloudfront.net", "amazonaws.com", "azurewebsites.net",
        "firebaseapp.com", "web.app", "ngrok.io", "ngrok-free.app", "trycloudflare.com",
        "repl.co", "glitch.me", "onrender.com", "fly.dev", "railway.app", "r2.dev",
        "appspot.com", "run.app", "githubusercontent.com", "s3.amazonaws.com",
    ))

    def resolves_to(domain, target):
        """True if `target` is one of the addresses `domain` resolves to."""
        try:
            import socket as _socket
            infos = _socket.getaddrinfo(domain, None)
            wanted = ipaddress.ip_address(str(target).strip("[]").split("%")[0])
            return any(ipaddress.ip_address(i[4][0].split("%")[0]) == wanted for i in infos)
        except Exception:
            return False

    def domain_key(host_name):
        name = str(host_name or "").strip("[]").lower().rstrip(".")
        try:
            ipaddress.ip_address(name)
            return name
        except ValueError:
            pass
        parts = name.split(".")
        # Shared hosting: every customer lives under the same registrable
        # domain, so allowing "github.io" would allow every GitHub page.
        if len(parts) > 2 and ".".join(parts[-2:]) in shared_hosting_suffixes:
            return ".".join(parts[-3:])
        if len(parts) > 2 and parts[-2] in ("co", "com", "org", "net", "gov", "edu", "ac") and len(parts[-1]) == 2:
            return ".".join(parts[-3:])
        return ".".join(parts[-2:]) if len(parts) >= 2 else name

    def loopback_free(plugin_id):
        # Trusted plugins may use loopback freely. Anything else is asked
        # once, because a local service (a proxy, a database, an admin
        # port) is reachable without leaving the machine.
        try:
            record = host._records.get(plugin_id)
            return bool(record is not None and (
                host.is_trusted_file(record.path) or host.is_forced_file(record.path)))
        except Exception:
            return False

    def check_net(plugin_id, host_name, *, require_consent=False):
        if is_local_host(host_name):
            if not require_consent and loopback_free(plugin_id):
                return
            host_name = "localhost"
        domain = domain_key(host_name)
        rule = net_rules.get(plugin_id, {}).get(domain)
        if rule == "allow":
            recent_dns.domain = (domain, time.time())
            return
        if (plugin_id, domain) in once:
            once.discard((plugin_id, domain))
            recent_dns.domain = (domain, time.time())
            return
        if rule == "deny":
            toast(plugin_id, "denied_net", target=domain)
            raise PermissionError(text("security_network", target=domain))

        def answer(value):
            if value == "always":
                with lock:
                    net_rules.setdefault(plugin_id, {})[domain] = "allow"
                save_state()
            elif value == "once":
                once.add((plugin_id, domain))
            elif value == "deny":
                with lock:
                    net_rules.setdefault(plugin_id, {})[domain] = "deny"
                save_state()

        event = ask("net", plugin_id, domain, answer, (
            (text("net_always"), "always", "positive"),
            (text("net_once"), "once", "neutral"),
            (text("deny"), "deny", "negative"),
        ))
        wait_answer(event)
        if net_rules.get(plugin_id, {}).get(domain) == "allow":
            recent_dns.domain = (domain, time.time())
            return
        if (plugin_id, domain) in once:
            once.discard((plugin_id, domain))
            recent_dns.domain = (domain, time.time())
            return
        log("%s: network denied %s" % (plugin_id, domain))
        raise PermissionError(text("security_network", target=domain))

    read_events = {"os.listdir", "os.scandir", "glob.glob"}
    write_events = {"os.remove", "os.rmdir", "os.mkdir", "os.chmod", "os.utime", "os.truncate",
                    "shutil.rmtree", "os.unlink"}
    pair_events = {"os.rename", "shutil.move", "shutil.copyfile", "shutil.copytree", "shutil.copymode",
                   "shutil.copystat", "os.symlink", "os.link"}
    process_events = {"subprocess.Popen", "os.system", "os.exec", "os.spawn", "os.posix_spawn",
                      "os.startfile", "os.fork", "os.forkpty", "os.kill", "os.killpg",
                      "_winapi.CreateProcess", "pty.spawn"}
    blocked_imports = {"cffi", "_cffi_backend"}
    internals = {"code.__new__", "marshal.loads", "marshal.load", "sys.settrace", "sys.setprofile",
                 "gc.get_objects", "gc.get_referrers", "gc.get_referents", "sys._current_frames",
                 "sys.addaudithook", "cpython.PyInterpreterState_Clear", "os.chdir", "os.chroot"}
    watched = read_events | write_events | pair_events | process_events | internals | {
        "open", "import", "sqlite3.connect", "socket.getaddrinfo", "socket.connect", "socket.sendto", "socket.sendmsg", "socket.bind", "socket.gethostbyname",
        "socket.gethostbyname_ex", "socket.getnameinfo", "urllib.Request", "http.client.connect",
        "winreg.CreateKey", "winreg.SetValue", "winreg.DeleteKey", "winreg.DeleteValue",
        "winreg.SaveKey", "winreg.LoadKey", "winreg.ConnectRegistry"}

    def hook(event, args):
        if event not in watched and not event.startswith("ctypes."):
            return
        if getattr(guard, "active", False):
            return
        guard.active = True
        try:
            plugin_id, importing = caller()
        finally:
            guard.active = False
        if plugin_id is None:
            return
        guard.active = True
        try:
            handle(event, args, plugin_id, importing)
        finally:
            guard.active = False

    def handle(event, args, plugin_id, importing):
        if event == "open":
            path, mode = args[0], args[1] if len(args) > 1 else "r"
            flags = args[2] if len(args) > 2 else 0
            write = bool(mode and any(c in str(mode) for c in "wax+")) or bool(
                isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_TRUNC))
            check_path(plugin_id, path, write, importing)
        elif event in read_events:
            if args and args[0] is not None:
                check_path(plugin_id, args[0], False, importing, event != "glob.glob")
        elif event in write_events:
            if args and args[0] is not None:
                check_path(plugin_id, args[0], True, importing, mkdir=(event == "os.mkdir"))
        elif event in pair_events:
            if args:
                check_path(plugin_id, args[0], event in ("os.rename", "shutil.move"), importing)
            if len(args) > 1:
                check_path(plugin_id, args[1], True, importing)
        elif event == "sqlite3.connect":
            database = args[0] if args else None
            if isinstance(database, bytes):
                database = database.decode("utf-8", "replace")
            if isinstance(database, os.PathLike):
                database = os.fspath(database)
            if isinstance(database, str) and database not in ("", ":memory:"):
                target = database
                if target.startswith("file:"):
                    target = urllib.parse.unquote(target[5:].split("?", 1)[0])
                    if target.startswith("///"):
                        target = target[3:]
                    elif target.startswith("//"):
                        target = target[2:]
                    if target in ("", ":memory:") or "mode=memory" in database:
                        return
                check_path(plugin_id, target, True, importing)
        elif event == "import":
            name = str(args[0] or "")
            if name.split(".")[0] in blocked_imports:
                log("%s: import %s blocked" % (plugin_id, name))
                toast(plugin_id, "native")
                raise ImportError(text("security_import", name=name))
        elif event.startswith("ctypes.") or event.startswith("winreg."):
            log("%s: %s blocked" % (plugin_id, event))
            toast(plugin_id, "native")
            raise PermissionError(text("security_native"))
        elif event in process_events:
            log("%s: %s blocked" % (plugin_id, event))
            toast(plugin_id, "process")
            raise PermissionError(text("security_launch"))
        elif event in internals:
            if importing and event in ("marshal.loads", "marshal.load", "code.__new__"):
                return
            log("%s: %s blocked" % (plugin_id, event))
            raise PermissionError(text("security_internal", name=event))
        elif event == "urllib.Request":
            url = str(args[0] or "")
            host_name = urllib.parse.urlsplit(url).hostname
            if host_name:
                check_net(plugin_id, host_name)
        elif event in ("socket.getaddrinfo", "socket.gethostbyname", "socket.gethostbyname_ex"):
            if args and args[0]:
                name = args[0].decode() if isinstance(args[0], bytes) else str(args[0])
                check_net(plugin_id, name)
        elif event == "http.client.connect":
            if len(args) > 1:
                check_net(plugin_id, str(args[1]))
        elif event == "socket.connect":
            address = args[1] if len(args) > 1 else None
            if isinstance(address, tuple) and address:
                target = str(address[0])
                if is_local_host(target) and loopback_free(plugin_id):
                    return
                # A recent allowed lookup only covers the addresses that domain
                # really resolves to, not any IP the plugin picks afterwards.
                last = getattr(recent_dns, "domain", None)
                if last and time.time() - last[1] < 60 and resolves_to(last[0], target):
                    return
                check_net(plugin_id, target)
        elif event in ("socket.sendto", "socket.sendmsg"):
            # UDP needs no connect(): sendto() goes straight to the address.
            address = args[1] if len(args) > 1 else None
            if event == "socket.sendmsg" and not isinstance(address, tuple):
                return
            if isinstance(address, tuple) and address:
                target = str(address[0])
                if is_local_host(target) and loopback_free(plugin_id):
                    return
                last = getattr(recent_dns, "domain", None)
                if last and time.time() - last[1] < 60 and resolves_to(last[0], target):
                    return
                check_net(plugin_id, target)
        elif event == "socket.bind":
            address = args[1] if len(args) > 1 else None
            if isinstance(address, tuple) and address and not is_local_host(address[0]):
                log("%s: bind %r blocked" % (plugin_id, address))
                raise PermissionError(text("security_listen"))

    def list_permissions(plugin_id):
        with lock:
            net = [{"key": k, "rule": v} for k, v in sorted(net_rules.get(plugin_id, {}).items())]
            paths = [{"key": p} for p in sorted(paths_allowed.get(plugin_id, ()))]
        return {"net": net, "paths": paths}

    def revoke(plugin_id, kind, key):
        if caller()[0] is not None:
            return False
        changed = False
        with lock:
            if kind == "net" and key in net_rules.get(plugin_id, {}):
                net_rules[plugin_id].pop(key, None)
                if not net_rules[plugin_id]:
                    net_rules.pop(plugin_id, None)
                once.discard((plugin_id, key))
                changed = True
            elif kind == "path" and key in paths_allowed.get(plugin_id, ()):
                paths_allowed[plugin_id].discard(key)
                if not paths_allowed[plugin_id]:
                    paths_allowed.pop(plugin_id, None)
                changed = True
            elif kind == "all":
                changed = (bool(net_rules.pop(plugin_id, None))
                           | bool(paths_allowed.pop(plugin_id, None))
                           | bool(consents.pop(plugin_id, None)))
        if changed:
            save_state()
        return changed

    import threading as _threading
    _orig_thread_start = _threading.Thread.start

    def _thread_start(self):
        try:
            pid = caller()[0]
            if pid is None:
                pid = thread_tag()
            if pid is not None:
                self._oxd_plugin = pid
        except Exception:
            pass
        return _orig_thread_start(self)

    _threading.Thread.start = _thread_start

    try:
        import _thread
        _orig_start_new = _thread.start_new_thread

        def _start_new_thread(function, args, kwargs=None):
            pid = None
            try:
                pid = caller()[0] or thread_tag()
            except Exception:
                pass
            if pid is None:
                return _orig_start_new(function, args, kwargs) if kwargs is not None \
                    else _orig_start_new(function, args)

            def run(*a, **k):
                tagged_threads[threading.get_ident()] = pid
                try:
                    return function(*a, **k)
                finally:
                    tagged_threads.pop(threading.get_ident(), None)
            return _orig_start_new(run, args, kwargs) if kwargs is not None else _orig_start_new(run, args)

        _thread.start_new_thread = _start_new_thread
    except Exception:
        pass

    # Direct _posixsubprocess.fork_exec calls skip the subprocess.Popen audit
    # event. Only subprocess.py itself may call it (and it audits first).
    try:
        import _posixsubprocess
        import subprocess as _subprocess
        _orig_fork_exec = _posixsubprocess.fork_exec

        def _fork_exec(*a, **k):
            frame = sys._getframe(1)
            if os.path.basename(frame.f_code.co_filename) != "subprocess.py":
                pid, _ = caller(2)
                if pid is not None:
                    log("%s: fork_exec blocked" % pid)
                    toast(pid, "process")
                    raise PermissionError(text("security_launch"))
            return _orig_fork_exec(*a, **k)

        _posixsubprocess.fork_exec = _fork_exec
        if getattr(_subprocess, "_fork_exec", None) is _orig_fork_exec:
            _subprocess._fork_exec = _fork_exec
    except Exception:
        pass

    sys.addaudithook(hook)
    log("installed")
    def grant_file(plugin_id, path):
        if caller()[0] is not None:
            return False
        key = absolute(path)
        if not key or classify(plugin_id, key, False, False) == "hard":
            return False
        with lock:
            files_granted.setdefault(plugin_id, set()).add(key)
        return True

    def consent_given(plugin_id, kind, token):
        with lock:
            return consents.get(plugin_id, {}).get(kind) == token

    def request_consent(plugin_id, kind, token, detail, on_allow):
        """Ask the user once (host only). Never blocks: on_allow runs on the
        main thread after "Allow"; "Deny" or closing the dialog does nothing."""
        if plugin_in_stack() or kind not in ("inproc", "deps"):
            return False

        def answer(value):
            if value != "always":
                return
            with lock:
                consents.setdefault(plugin_id, {})[kind] = token
            save_state()
            mod = native()
            try:
                guard.active = True
                if mod is not None and hasattr(mod, "run_on_main"):
                    mod.run_on_main(on_allow, 0)
                else:
                    on_allow()
            except Exception as e:
                log("consent callback failed: %r" % e)
            finally:
                guard.active = False

        ask(kind, plugin_id, detail, answer, (
            (text("consent_allow"), "always", "positive"),
            (text("deny"), "deny", "negative"),
        ))
        return True

    host._oxd_consent_given = consent_given
    host._oxd_request_consent = request_consent
    host._oxd_check_net = check_net
    return list_permissions, revoke, grant_file, text, plugin_in_stack
