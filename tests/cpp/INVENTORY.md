# oxDesktop C++ inventory

Baseline: Telegram Desktop v7.5.3, commit 2ace1e894515be4cf8c9e9c69347346404effe42. The table covers the oxdesk directory. Functions are principal entry points and internal helpers; headers belong to the matching implementation. The test column distinguishes implemented coverage from proposed work.

| Files in Telegram/SourceFiles/oxdesk | Functions / classes | Risk | Tests |
| --- | --- | --- | --- |
| `oxdesk_app_icon.cpp / oxdesk_app_icon.h` | Lighter, AccentColor, Glyph, IconPath, IconFile, SetShortcutIcon, UpdatePinned, Variants, UsesCustomIcon, Render, Current, ApplyToShortcuts, Apply | Shortcut and icon state | Temporary shortcut and icon fixtures |
| `oxdesk_arrow_3d.cpp / oxdesk_arrow_3d.h` | ShiftColor, BlendColors, ToVec3, EaseOutQuint, EaseInOutCubic, Overshoot, ReadResourceText, BlurAlphaRegion, MakeSolidTexture, QWidget, Arrow3DWidget::setModel, Arrow3DWidget::BuildDeltaModel, Arrow3DWidget::setSupporterNumber, Arrow3DWidget::setSupporterText | Rendering and image bounds | Offscreen image and geometry tests |
| `oxdesk_badges.cpp / oxdesk_badges.h` | State, NotifyBadgeChanges, CachePath, LegacyProfilesPath, LegacyBadgesPath, ReadId, BareId, ReadProfileSource, ProfileSourceName, ApplySingleProfile, ApplyProfiles, SaveToCache, ScheduleSaveToCache, ApplyTrustedHashes | Registry precedence and cached profiles | JSON merge and stale-cache tests |
| `oxdesk_bot_account.cpp / oxdesk_bot_account.h` | Serialize, Deserialize, UserPeer, IsMinUser, ChatPeer, IsMinChat, MakeDialog, Find, _session, Tracker::loadIds, Tracker::loadCache, Tracker::remember, Tracker::storeMessage, Tracker::storeUser | Serialized messages and cache lifetime | Truncated serialization and retention tests |
| `oxdesk_changelog_parser.cpp / oxdesk_changelog_parser.h` | ParseReleases | Versions, dates and language sections | Implemented GoogleTest and fuzz harness |
| `oxdesk_changelog.cpp / oxdesk_changelog.h` | Instance, CurrentKey, FormatItem, ParseReleasesFromText, ReadLocalChangelogText, EnsureCurrentVersionChangelog, ApplyFallback, Load, FillReleaseContent, Fill, ShowLoaded, ShowWhenReady, Start, Show | Malformed release text and links | Parser fixtures implemented; UI language selection proposed |
| `oxdesk_companion.cpp / oxdesk_companion.h` | ClearFrames, PrepareFrames, ModelNames, OutfitNames, PaletteNames, SizeNames, PeerIdValue, ReadAppearance, GitBlobHash, ValidCompanionFile, Cache, TileImage, UpdatePreview, AddPreview | Downloaded assets and appearance cache | Profile validation and hashes implemented; cache refresh proposed |
| `oxdesk_companion_model.cpp / oxdesk_companion_model.h` | Color, Blend, Rasterize, CompanionPaletteColor, CompanionModel::ellipsoid, CompanionModel::cone, CompanionModel::setAppearance, CompanionForBadge, CompanionLimitsForBadge, CompanionRole, CompanionAllowed, CompanionModel::paint | Geometry and invalid appearance | Implemented offscreen rendering and boundary tests |
| `oxdesk_config.cpp / oxdesk_config.h` | Defaults, PortableOptions, ReadBackup, Config::Instance, _saveTimer, Config::setWorkingDir, Config::path, Config::load, Config::hasKey, Config::value, Config::set, Config::setNow, Config::boolValue, Config::intValue | Settings persistence and defaults | Portable settings round trips implemented; file persistence proposed |
| `oxdesk_crash_handler.cpp / oxdesk_crash_handler.h` | AppendModuleOffset, WriteSummary, WriteMinidump, Filter, Install, TakeLastCrashSummary | Crash reporting and filesystem failures | Isolated subprocess and temporary paths |
| `oxdesk_cross_send.cpp / oxdesk_cross_send.h` | TempFolder, ToTags, SendParts, ChooseAndSend, Proceed, CheckReady, HasOtherAccounts, AddSendFromAccountActions, SendFromAccount | Account routing and attachment lifetime | Controlled session integration tests |
| `oxdesk_demo.cpp / oxdesk_demo.h` | DemoViewValue, DemoScreenshotPathValue, DeltaEmblemIcon, FormatClientVersion, AddDemoRow, ShowDemoSettings, ShowDemoAppearance, ShowDemoPlugins, ShowDemoChats, ParseSection, DispatchSection, IsActive, View, ScreenshotPath | Demo navigation and resource paths | Offscreen navigation tests |
| `oxdesk_full_player.cpp / oxdesk_full_player.h` | S, EnsureGlobalLyricsFollower, ParseSynced, CleanTitle, FirstArtist, FormatTime, Mix, Darken, RpWidget, View::resizeGetHeight, View::length, View::position, View::loadTrack, View::checkCover | Playback state and lyric parsing | Parser and controlled player tests |
| `oxdesk_icon_pack.cpp / oxdesk_icon_pack.h` | MigrateLegacyPacks, PacksDirectory, EncodeActivePacks, DecodeActivePacks, ValidPackId, CopyPackContents, SupportedImagePath, ZipError, OpenZipFile, ReadZipFile, WriteZipFile, TellZipFile, SeekZipFile, CloseZipFile | Archive extraction and active packs | Metadata tests implemented; archive installation proposed |
| `oxdesk_icon_pack_validation.cpp / oxdesk_icon_pack_validation.h` | ValidResourceName, SafeRelativePath, WithoutJsonComments, HasUniqueJsonObjectKeys, NormalizeSvg, SafeSvg | Path traversal, JSON and SVG validation | Implemented GoogleTest and fuzz harness |
| `oxdesk_intro_bot.cpp / oxdesk_intro_bot.h` | LooksLikeBotToken, Step, BotTokenWidget::resizeEvent, BotTokenWidget::setInnerFocus, BotTokenWidget::activate, BotTokenWidget::cancelled, BotTokenWidget::submit, BotTokenWidget::submitFail | Bot token validation and setup | Boundary token and controlled API tests |
| `oxdesk_lyrics.cpp / oxdesk_lyrics.h` | ParseLrc, Fetch, ShowBox | Timestamp parsing and network failure | Parser fixtures implemented; network tests proposed |
| `oxdesk_media_cache.cpp / oxdesk_media_cache.h` | Cache, CachePath, Load, Save, ComputeFileHash, Put, Has, Invalidate, Clear | Cache expiry, hashing and locking | File hash tests implemented; cache concurrency tests proposed |
| `oxdesk_memory_trim.cpp / oxdesk_memory_trim.h` | Trim, Start | Platform memory trimming and timer lifetime | Platform-specific isolated tests |
| `oxdesk_ocr.cpp / oxdesk_ocr.h` | NetworkManager, TargetLanguageCode, Strings, DefaultProfile, LocateRapidOcr, PrepareImageForOcr, ProcessSafeFilePath, ParseRapidOcrOutput, FindTesseractBinary, EncodePngUnderLimit, ExtractViaOcrSpace, ExtractTextCloud, RunProcessOcr, ExtractWithTesseractOrCloud | Image preparation and OCR output parsing | Temporary images and malformed output |
| `oxdesk_ocr_assets.cpp / oxdesk_ocr_assets.h` | Components, CandidateDir, RuntimeDir, TargetPath, RuntimeInstalled, FormatMb, FormatEta, ParseKeysFile, CreateState, AssetsInstalled, ShowAssetsBox | Legacy asset installation, not in client source list | Review build reachability before testing |
| `oxdesk_pdf_viewer.cpp / oxdesk_pdf_viewer.h` | Render, Supported, Show | PDF parsing and resource limits | Corrupt documents in isolated tests |
| `oxdesk_plugin_hash.cpp / oxdesk_plugin_hash.h` | Sha256 | File integrity and missing files | Implemented temporary-file hash tests |
| `oxdesk_plugin_install_review.cpp / oxdesk_plugin_install_review.h` | ShowPluginInstallReview | Install confirmation and trust routing | Controlled UI integration tests |
| `oxdesk_plugin_qt_types.cpp / oxdesk_plugin_qt_types.h` | QtJsonType, QtArgument | Qt argument conversion and unsupported types | Implemented conversion and rejection tests |
| `oxdesk_plugin_trust.cpp / oxdesk_plugin_trust.h` | CatalogChanges, Finish, Release, Download, CheckCandidate, Search, Sources, SourcesChanges, VerifiedCatalogInvite, RefreshCatalogSources, TrustedChannels, SetCatalogTrustedChannels, TrustedEmoji, IsTrustedChannel | Trusted source verification and asynchronous completion | Controlled transport and state tests |
| `oxdesk_settings.cpp / oxdesk_settings.h` | AddInnerToggle, Config, AddToggle, AddChoice, AddValueChoice, AddLink, AddSlider, AddSwitchGroup, AddPreview, PaintAvatarPreview, AddLivePreview, PaintTextBars, PaintLastSeenPreview, PaintFolderTabsPreview | Settings controls and persistence | Offscreen controls and temporary settings |
| `oxdesk_shot_image.cpp / oxdesk_shot_image.h` | CropTransparentBounds | Alpha bounds and pixel ratio | Implemented image tests |
| `oxdesk_shot.cpp / oxdesk_shot.h` | CropTransparentBounds, TakeMessagesShot, TakeMessageShot | Image cropping and empty bounds | Offscreen image boundary tests |
| `oxdesk_update.cpp / oxdesk_update.h` | Instance, Current, Installed, RunInstaller, Download, LocalProxyPath, CleanupProxyBackups, UpdateProxyEngine, Check, Start, CheckNow, Build, VersionText, AvailableValue | Update asset selection and installer lifecycle | Controlled release responses and subprocess tests |
| `oxdesk_update_version.cpp / oxdesk_update_version.h` | ParseVersion | Version parsing and comparison inputs | Implemented version boundary tests |
| `oxdesk_views.cpp / oxdesk_views.h` | Sheets, Widgets, TouchBridges, Canvases, DecodedBitmaps, SetTouchListenerEnabled, ActiveController, Interaction, FromArgb, SheetWidth, AlignmentFromGravity, ApplySize, ApplyBackground, BuildNode | Plugin UI handles and object lifetime | Offscreen lifecycle and concurrency tests |
| `oxdesk_welcome.cpp / oxdesk_welcome.h` | Lifetime, AddPoint, AddLinkButton, FillUnofficialInfo, ShowWelcomeBox, ShowSponsorBox, CheckSponsorChannel, StartWelcome | Welcome flow and external links | Offscreen navigation and controlled responses |
| `oxdesk_ws_proxy.cpp / oxdesk_ws_proxy.h` | Instance, ConfiguredAutoTimeout, ConfiguredAutoRetryDelay, NativeBinary, Secret, PortFree, ChoosePort, Launch, ScheduleRestart, Available, Enabled, Version, Port, CurrentEndpoint | Proxy process lifecycle and retry state | Loopback and controlled process tests |

| `oxdesk_box_buttons.h` | BoxButtonsWidth, FitBoxToButtons | Button clipping | Offscreen layout tests |
| `oxdesk_icon_button.h` | Icon button helpers | Rendering and hit testing | Offscreen interaction tests |
| `oxdesk_material_surface.h` | Material surface helpers | Alpha and corner clipping | Offscreen pixel tests |
| `oxdesk_see_through.h` | PaintSeeThroughBand, PaintSeeThroughBands | Blur bounds and repaint lifetime | Offscreen rendering tests |
| `oxdesk_see_through_paint.h` | RenderingSeeThroughBand | Thread-local paint recursion guard | Concurrent rendering tests |

| `oxdesk_lyrics_parser.cpp / oxdesk_lyrics_parser.h` | ParseLrc | Timestamp and malformed lines | Implemented parser tests |
| `oxdesk_media_hash.cpp / oxdesk_media_hash.h` | ComputeFileHash | Sampled file changes | Implemented temporary-file tests |

## Extera modules

| Module | Risk | Coverage |
| --- | --- | --- |
| extera_math_parser | Invalid expressions, recursion, non-finite results | Unit tests and fuzzing |
| extera_strings_parser | Truncated escapes and Unicode | Unit tests and fuzzing |
| extera_url_cleaner | Query encoding and retained parameters | Unit and randomized tests |
| extera_regdate | Embedded table, interpolation and boundaries | Resource-backed unit tests |
| extera_lastseen_data | Invalid records, stale timestamps and retention | Unit tests and fuzzing |
| extera_lang | Translation loading and integration | Parser covered; UI integration pending |
| extera_utils | Math and URL integration, time zones and currency | Math and URL helpers covered; remaining features pending |
| extera_plugins, extera_plugins_ui | Plugin lifecycle and UI bridges | Separate SDK and isolation workflows; native UI integration pending |
| extera_feed, extera_menu, extera_navigation, extera_search_filter | Navigation and selection | Client integration pending |
| extera_ai_chat, extera_ip_info, extera_platform, extera_security | Network, platform and confirmation flows | Client integration pending |
| extera_ghost, extera_round_video, extera_streamer, extera_lastseen | Privacy, playback and persistence | Last-seen data covered; client integration pending |

## Scope and limitations

The standalone target compiles 18 production translation units. It covers icon validation and metadata, portable settings, changelog and lyrics parsing, URL cleanup, string parsing, plugin argument conversion and hashing, media hashing, companion rules, profiles and rendering, screenshot cropping, mathematical expressions and registration date estimation and local last-seen persistence. The client links these same implementations.

The table above also lists proposed integration tests for the remaining client-dependent code. Those entries are not implemented coverage. In particular, plugin UI and session integration, network requests, installer behavior and platform services require the full client or controlled integration environments.

The extera directory comes from the ExteraGram-derived layer and cannot be attributed wholesale to oxDesktop. The Qt bridge in extera_plugins.cpp calls the extracted conversion module. Existing Telegram files contain both upstream and integration code. See integration-hunks.tsv for candidate integration hunks relative to the baseline. Its Git context labels are heuristic and require review.

Coverage reports include only the instrumented sources. They do not measure the whole client or the Telegram and third-party code. The Rust WebSocket proxy has its own cargo tests in ws-proxy-tests.yml.

To compare against upstream locally, fetch the tag with `git fetch --no-tags upstream refs/tags/v7.5.3` and compare against the commit above. The baseline must be available locally.
