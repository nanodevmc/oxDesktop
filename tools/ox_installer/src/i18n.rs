include!(concat!(env!("OUT_DIR"), "/locales_gen.rs"));

pub static FALLBACK_LOCALE: LocaleStrings = LocaleStrings {
    code: "en",
    revision_installer_label: "Installer: ",
    revision_installed_newer: "Installed build is newer. Use the installer for the installed commit to verify its files.",
    revision_installer_newer: "This installer is newer. Install it to update the client, or use the installed commit's installer to verify files.",
    revision_unordered: "The builds have different commits with the same timestamp. Use the installer matching the installed commit to verify files.",
    name: "English",
    tag: "EN",
    slogan: "Fast and secure Telegram desktop client with anti-censorship",
    folder: "Folder:",
    browse: "Browse...",
    current: "Current: ",
    new_version: "New version: ",
    installed: "✓ Already installed",
    folder_installed: "Client installed in this folder",
    folder_empty: "Client not installed in this folder",
    client_running: "Close oxDesktop, including its tray icon (right-click → “Close oxDesktop”), then click Install or Repair again.",
    process_check_failed: "Could not check whether oxDesktop is running. Installation has stopped.",
    downgrade: "! Beta / newer version",
    cancel: "Cancel",
    install: "Install",
    title_installing: "Installing oxDesktop",
    unpacking: "Extracting client files...",
    title_finished: "oxDesktop Installed",
    installed_sub: "The client has been successfully installed",
    launch_now: "Launch oxDesktop now",
    finish: "Finish",
    verify: "Verify files",
    repair: "Repair",
    checking: "Checking files…",
    verify_ok: "All installed files match this installer.",
    verify_failed: "File missing, unreadable or different from this installer: {path}.\n\nRepair using this installer?",
    rollback_failed: "Could not restore every file. Backups are in {path}.",
    integration_failed: "The files were installed, but some shortcuts or the uninstall entry could not be created.",
    error_title: "Installation error",
    error_install: "Could not extract the client files or access the installation folder.",
    error_space_query: "Could not check free space in {path} (Windows error {error}). Installation has stopped.",
    error_space_size: "Could not calculate the required installation space: the payload is too large.",
    error_space_insufficient: "Not enough free space on the installation drive.\n\nRequired: {required}\nAvailable: {available}\n\nChoose another folder or free up space and try again.",
    downgrade_title: "Downgrade Warning",
    downgrade_msg: "A newer or pre-release (beta/dev) version of oxDesktop is already installed.\n\nDo you really want to install an older version?",
};

impl LocaleStrings {
    pub fn by_code(code: &str) -> &'static LocaleStrings {
        for loc in AVAILABLE_LOCALES {
            if loc.code.eq_ignore_ascii_case(code) {
                return loc;
            }
        }
        if !AVAILABLE_LOCALES.is_empty() {
            &AVAILABLE_LOCALES[0]
        } else {
            &FALLBACK_LOCALE
        }
    }

    pub fn default_system() -> usize {
        #[cfg(windows)]
        {
            let lang_id = unsafe { crate::app::GetUserDefaultUILanguage() };
            let primary = lang_id & 0x3FF;
            let code = match primary {
                0x19 => "ru",
                0x22 => "uk",
                0x23 => "be",
                0x0A => "es",
                _ => "en",
            };
            for (i, loc) in AVAILABLE_LOCALES.iter().enumerate() {
                if loc.code.eq_ignore_ascii_case(code) {
                    return i;
                }
            }
        }
        #[cfg(not(windows))]
        {
            if let Ok(lang) = std::env::var("LANG") {
                let l = lang.to_lowercase();
                for (i, loc) in AVAILABLE_LOCALES.iter().enumerate() {
                    if l.contains(loc.code) {
                        return i;
                    }
                }
            }
        }
        0
    }
}
