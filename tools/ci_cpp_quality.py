import argparse
import json
import pathlib
import subprocess


ROOT = pathlib.Path(__file__).resolve().parents[1]
SOURCES = (
    ROOT / "Telegram/SourceFiles/oxdesk/oxdesk_shot_image.cpp",
    ROOT / "Telegram/SourceFiles/oxdesk/oxdesk_changelog_parser.cpp",
    ROOT / "Telegram/SourceFiles/oxdesk/oxdesk_icon_pack_validation.cpp",
    ROOT / "Telegram/SourceFiles/oxdesk/oxdesk_update_version.cpp",
    ROOT / "Telegram/SourceFiles/oxdesk/oxdesk_plugin_qt_types.cpp",
    ROOT / "Telegram/SourceFiles/oxdesk/oxdesk_plugin_hash.cpp",
    ROOT / "Telegram/SourceFiles/oxdesk/oxdesk_lyrics_parser.cpp",
    ROOT / "Telegram/SourceFiles/oxdesk/oxdesk_media_hash.cpp",
    ROOT / "Telegram/SourceFiles/oxdesk/oxdesk_icon_pack_metadata.cpp",
    ROOT / "Telegram/SourceFiles/oxdesk/oxdesk_portable_settings.cpp",
    ROOT / "Telegram/SourceFiles/extera/extera_strings_parser.cpp",
    ROOT / "Telegram/SourceFiles/extera/extera_lastseen_data.cpp",
    ROOT / "Telegram/SourceFiles/extera/extera_regdate.cpp",
    ROOT / "Telegram/SourceFiles/extera/extera_math_parser.cpp",
    ROOT / "Telegram/SourceFiles/extera/extera_url_cleaner.cpp",
    ROOT / "Telegram/SourceFiles/oxdesk/oxdesk_companion_rules.cpp",
    ROOT / "Telegram/SourceFiles/oxdesk/oxdesk_companion_profile.cpp",
    ROOT / "Telegram/SourceFiles/oxdesk/oxdesk_companion_model.cpp",
)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("build_dir", type=pathlib.Path)
    args = parser.parse_args()
    build = args.build_dir.resolve()
    commands = json.loads((build / "compile_commands.json").read_text())
    selected = [
        entry for entry in commands
        if (pathlib.Path(entry["directory"]) / entry["file"]).resolve() in SOURCES
    ]
    if len(selected) != len(SOURCES):
        raise SystemExit("Missing or duplicate oxDesktop compile commands")
    scoped = build / "oxdesktop-compile-commands.json"
    scoped.write_text(json.dumps(selected, indent=2))
    for source in SOURCES:
        for checks in (None, "-*,clang-analyzer-*"):
            command = ["clang-tidy", "-p", str(build), str(source),
                       "--config-file=" + str(ROOT / ".clang-tidy")]
            if checks:
                command += ["--checks=" + checks, "--warnings-as-errors=clang-analyzer-*"]
            subprocess.run(command, cwd=ROOT, check=True)
    subprocess.run([
        "cppcheck", "--project=" + str(scoped), "--enable=warning,performance,portability",
        "--error-exitcode=1", "--suppress=missingIncludeSystem", "--inline-suppr",
    ], cwd=ROOT, check=True)


if __name__ == "__main__":
    main()
