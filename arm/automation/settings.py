"""
All automation settings in one place: default, type, group and help text.

The same keys are in setup/arm.yaml (so arm.yaml gets them on upgrade) and are shown on
Settings > Automation. Code reads them with ``get(KEY)``, which falls back to the
default here when arm.yaml doesn't have the key yet.
"""
import dataclasses


@dataclasses.dataclass(frozen=True)
class Setting:
    key: str
    default: object
    kind: str            # bool | int | str | secret | choice | time | lang | langs
    group: str
    label: str
    help: str
    choices: tuple = ()


GROUPS = (
    ("notify", "Phone notifications (ntfy)"),
    ("identify", "Identification"),
    ("before", "Before ripping"),
    ("titles", "Titles, cuts and languages"),
    ("languages", "Languages"),
    ("checks", "Checks and retries"),
    ("hardware", "Hardware encoding"),
    ("jellyfin", "Jellyfin"),
    ("housekeeping", "Housekeeping"),
)

SCHEMA = (
    # Phone notifications
    Setting("NTFY_SERVER", "", "str", "notify", "ntfy server",
            "Address of your ntfy server, e.g. https://ntfy.example.com. Leave empty to turn phone "
            "notifications off."),
    Setting("NTFY_TOPIC", "", "str", "notify", "ntfy topic", "Topic your phone is subscribed to."),
    Setting("NTFY_TOKEN", "", "secret", "notify", "ntfy access token",
            "Only needed if your ntfy server requires a login (tk_...)."),
    Setting("NTFY_SEND_ALL", False, "bool", "notify", "Send every ARM notification",
            "Also send ARM's normal messages (disc found, rip complete, ...) to ntfy. When off, ntfy only "
            "gets things that need you, problems and the daily summary."),
    Setting("ARM_PHONE_URL", "", "str", "notify", "A2RM address for your phone",
            "How your phone reaches this A2RM, used for the buttons in notifications, "
            "e.g. http://192.168.1.50:8080. Empty uses UI_BASE_URL."),

    # Identification
    Setting("CONFIDENCE_ENABLED", True, "bool", "identify", "Score identification confidence",
            "Rate how sure A2RM is about each disc's title (0-100) from the label, the TMDb runtime and "
            "earlier rips of the same disc."),
    Setting("CONFIDENCE_NOTIFY_BELOW", 70, "int", "identify", "Ask me below",
            "Below this score A2RM sends a notification with Confirm / Pick another buttons and waits for you."),
    Setting("CONFIDENCE_SKIP_WAIT_ABOVE", 90, "int", "identify", "Don't wait above",
            "At or above this score A2RM skips the manual-wait period and starts ripping right away. "
            "0 = always wait as usual."),
    Setting("LOW_CONFIDENCE_WAIT_TIME", 900, "int", "identify", "Wait for low confidence (seconds)",
            "How long to wait for you when the score is low. After that A2RM rips with its best guess. "
            "0 = use MANUAL_WAIT_TIME."),
    Setting("AUTOLINK_MIN", 85, "int", "identify", "Scan and link: link at this score",
            "Library > Files > Scan and link files the items no job tracks whose TMDb match scores at least this "
            "(0-100, from the name, the year and the length). Lower ones are only listed."),
    Setting("LOW_CONFIDENCE_ACTION", "unidentified", "choice", "identify", "When nobody answers",
            "Low confidence and the wait ran out: unidentified = rip as usual but file it under "
            "unidentified/<label> (job N)/ with stills to help you recognise it, and move it when you accept or "
            "pick the title; guess = file it under A2RM's guess (the old behaviour).", ("unidentified", "guess")),
    Setting("START_NOW_BUTTONS", True, "bool", "identify", "\"Start now\" buttons",
            "While A2RM waits before ripping, show a Start now button (home page drive bay, job page and the "
            "phone notification when it has room) that ends the wait and keeps the current title."),
    Setting("DISCDB_LOOKUP", False, "bool", "identify", "Look discs up in TheDiscDB",
            "Compute the disc's TheDiscDB hash (from its file sizes, on this server) and look it up on "
            "thediscdb.com. Only the 32-character hash is sent. A known disc gets its title, a top confidence "
            "score, the right main title / extras and the TV episode numbers. Off by default because it "
            "contacts an outside service."),
    Setting("DISCDB_URL", "https://thediscdb.com/graphql", "str", "identify", "TheDiscDB address",
            "GraphQL address used for the lookup."),
    Setting("BARCODE_SCAN", True, "bool", "identify", "\"Scan a case\" buttons",
            "Home shows \"Scan a case\": take a photo of the barcode on a disc's case (or type its numbers) and the "
            "next disc you insert gets that title, unless its label clearly says something else. The barcode is "
            "read on your phone; only the digits are looked up, and only when you scan."),
    Setting("BARCODE_DISCDB", True, "bool", "identify", "Look barcodes up in TheDiscDB",
            "Ask thediscdb.com about the barcode first: it knows the exact release, edition and discs."),
    Setting("BARCODE_UPCDB", True, "bool", "identify", "Look barcodes up in a UPC database",
            "If TheDiscDB doesn't know it, ask upcitemdb.com for the product name (free, about 100 lookups a day) "
            "and search TMDb for it."),
    Setting("BARCODE_WAIT_MINUTES", 30, "int", "identify", "A scan waits for its disc (minutes)",
            "How long a scan waits for the next disc before it's dropped."),
    Setting("TITLE_OCR", False, "bool", "identify", "Read the title card (OCR)",
            "When A2RM isn't sure about a disc, read the text on frames from the first 5 minutes of the main "
            "file with Tesseract (on this server) and search TMDb for it; a match with the right runtime "
            "becomes the job's suggestion. Works for titles in plain type, not stylised logos. Needs "
            "tesseract-ocr in the image (A2RM's Dockerfile installs it)."),
    Setting("RUNTIME_MATCHING", True, "bool", "identify", "Use the runtime to identify",
            "When the label is vague, search TMDb and pick the result whose runtime matches the main title."),

    # Before ripping
    Setting("ALREADY_RIPPED_ACTION", "notify", "choice", "before", "Disc already ripped",
            "What to do when the same disc was ripped before and its files still exist: "
            "rip = rip again, notify = rip and tell you, skip = eject without ripping.",
            ("rip", "notify", "skip")),
    Setting("MIN_FREE_GB_DVD", 20, "int", "before", "Free space needed for a DVD (GB)",
            "Free space A2RM needs in the raw, transcode and completed folders before ripping a DVD."),
    Setting("MIN_FREE_GB_BLURAY", 80, "int", "before", "Free space needed for a Blu-ray (GB)",
            "Same for Blu-rays."),
    Setting("DISK_SPACE_ACTION", "wait", "choice", "before", "When space is short",
            "wait = notify and check every 5 minutes for up to 2 hours, fail = stop the job, ignore = rip anyway.",
            ("wait", "fail", "ignore")),

    # Titles
    Setting("TITLE_ANALYSIS", True, "bool", "titles", "Analyse the disc's titles",
            "Work out which titles are the main feature, other cuts, language versions, duplicates, extras "
            "or TV episodes, rip only what's needed and name the files accordingly."),
    Setting("KEEP_ALTERNATE_CUTS", True, "bool", "titles", "Keep other cuts",
            "Also rip theatrical / extended / director's cuts. They're saved next to the movie as versions "
            "Jellyfin can switch between."),
    Setting("SKIP_DUPLICATE_TITLES", True, "bool", "titles", "Skip duplicate titles",
            "Don't rip titles that are exact copies of another title (common on protected discs) or "
            "\"play all\" titles on TV discs."),
    Setting("ORGANIZE_EXTRAS", True, "bool", "titles", "Name extras",
            "Put extras in the extras folder with readable names instead of B1_t03.mkv."),
    Setting("MOVIE_NAME_PATTERN", "{Title} ({Year})", "str", "titles", "Movie file name",
            "Name of the movie file. Tokens: {Title} {Year} {Edition} {ImdbId}. Other cuts and language "
            "versions add \" - {Edition}\" unless the pattern has {Edition}. The folder stays Title (Year)."),
    Setting("EPISODE_NAME_PATTERN", "{Show} S{Season:00}E{Episode:00}", "str", "titles", "Episode file name",
            "Name of TV episode files. Tokens: {Show} {Year} {Season} {Episode} {EpisodeTitle} (from TMDb) "
            "{ImdbId}; {Season:00} pads to 2 digits."),
    Setting("SEASON_FOLDER_PATTERN", "Season {Season:00}", "str", "titles", "Season folder name",
            "Folder for each season's episodes inside the show folder. Token: {Season}."),
    Setting("TV_EPISODE_MATCHING", True, "bool", "titles", "Match TV episodes",
            "Match titles to episodes using TMDb episode runtimes and name them Show S01E03.mkv."),
    Setting("TV_SEASON_CHOICE", True, "bool", "titles", "Let me pick the season",
            "When you pick a TV show (title search or the job page), also offer its seasons from TMDb and the "
            "first episode on this disc. Episode naming then uses your choice instead of guessing from the label."),

    # Checks
    Setting("VERIFY_OUTPUT", True, "bool", "checks", "Check finished files",
            "Compare each finished file's length with the disc title before deleting the raw rip. "
            "If one is short, the raw files are kept and you're told."),
    Setting("VERIFY_TOLERANCE_SECONDS", 90, "int", "checks", "Allowed difference (seconds)",
            "How much shorter a file may be than its title before it counts as cut off."),
    Setting("READ_ERROR_RETRIES", 1, "int", "checks", "Retries after a MakeMKV failure",
            "Retry the rip this many times. If it still fails you get \"clean the disc or try the other drive\"."),
    Setting("CHECK_UNFINALIZED", True, "bool", "checks", "Check MakeMKV's files are complete",
            "After each MakeMKV rip, check every .mkv starts with a Matroska header. An interrupted MakeMKV leaves "
            "\"not properly finalized\" files nothing can open: they're renamed to .unfinalized (kept, repairable "
            "with scripts/a2rm-repair-mkv.py) and the rip is retried or fails with that reason."),
    Setting("STUCK_JOB_MINUTES", 30, "int", "checks", "Stuck after (minutes)",
            "A rip or transcode with no progress for this long counts as stuck. 0 = off."),
    Setting("STUCK_JOB_ACTION", "abandon", "choice", "checks", "When a job is stuck",
            "notify = tell you, abandon = stop it cleanly, eject and tell you.", ("notify", "abandon")),

    # Languages
    Setting("PREFERRED_LANGUAGE", "eng", "lang", "languages", "Preferred language",
            "Picks the main version when a disc has the movie in several languages."),
    Setting("KEEP_OTHER_LANGUAGE_VERSIONS", False, "bool", "languages", "Keep other language versions",
            "Also rip the movie's versions in other languages. When A2RM can't tell which version is yours, "
            "it keeps them all and asks."),
    Setting("TRIM_TRACKS", False, "bool", "languages", "Keep only my languages",
            "Only keep audio and subtitle tracks in the languages below (plus commentary and forced subtitles) "
            "when transcoding with HandBrake."),
    Setting("KEEP_AUDIO_LANGUAGES", "eng", "langs", "languages", "Audio languages to keep",
            "With \"Keep only my languages\" on. Pick one or more (Ctrl/Cmd-click)."),
    Setting("KEEP_SUBTITLE_LANGUAGES", "eng", "langs", "languages", "Subtitle languages to keep",
            "With \"Keep only my languages\" on. Pick one or more (Ctrl/Cmd-click)."),

    # Hardware encoding
    Setting("HW_ENCODER_CHECK", True, "bool", "hardware", "Test the hardware encoder before ripping",
            "When HB_ARGS_DVD / HB_ARGS_BD ask for a GPU encoder (qsv_h264, nvenc_h265, ...), run a 3-second test "
            "encode before ripping (cached for 10 minutes) and warn you if it fails. HandBrake's own "
            "\"qsv is available\" message can't be trusted."),
    Setting("RECORD_ENCODER", True, "bool", "hardware", "Show the encoder each job used",
            "Read HandBrake's output after each transcode and show the encoder (e.g. QSV H.264 (GPU) or x264 (CPU)) "
            "and average speed on the job page and the library, with a warning when HB_ARGS asked for the GPU but "
            "HandBrake used the CPU."),
    Setting("HW_DECODE_BLURAY", False, "bool", "hardware", "Decode Blu-rays on the GPU",
            "Add HandBrake's QSV decoding option to Blu-ray transcodes that use a QSV encoder, but only after the "
            "decode test on the Hardware check page passed (within a week). Check one real disc's quality first."),
    Setting("HW_ENCODER_FALLBACK", True, "bool", "hardware", "Fall back to the CPU",
            "If the hardware encoder fails (the test before ripping, or HandBrake itself), transcode on the CPU "
            "with x264/x265 instead of failing the job after the rip. Slower, and you're told."),
    Setting("TRANSCODE_QUEUE", False, "bool", "hardware", "Transcode at set hours",
            "Rip each disc right away, but wait to transcode until the hours below (and one at a time). The drive "
            "is freed after the rip, so the next disc can go in; Home lists the queue with Start now, Move up/down "
            "and Pause. Raw rips stay on disk until their transcode is done, so leave room for them."),
    Setting("TRANSCODE_START", "23:00", "time", "hardware", "Transcodes start at", "24-hour time, HH:MM."),
    Setting("TRANSCODE_END", "07:00", "time", "hardware", "Transcodes stop starting at",
            "24-hour time, HH:MM. A transcode that is running at this time finishes; the next waits for tomorrow. "
            "Same as the start time = any time."),
    Setting("TRANSCODE_AT_ONCE", 1, "int", "hardware", "Transcodes at once",
            "How many queued transcodes run together."),
    Setting("TRANSCODE_NOT_WHILE_RIPPING", True, "bool", "hardware", "Not while a disc rips",
            "Queued transcodes wait while a disc is ripping, so the rip gets the whole machine."),

    # Jellyfin
    Setting("JELLYFIN_URL", "", "str", "jellyfin", "Jellyfin address",
            "e.g. http://192.168.1.50:8096. Leave empty to turn this off."),
    Setting("JELLYFIN_API_KEY", "", "secret", "jellyfin", "Jellyfin API key",
            "Create one in Jellyfin: Dashboard > API Keys."),
    Setting("JELLYFIN_MEDIA_ROOT", "/media", "str", "jellyfin", "Media folder in Jellyfin",
            "Where Jellyfin sees your NAS media share."),
    Setting("JELLYFIN_FOLDER_MAP", "movies=Movies;tv=TV Shows;unidentified=unidentified;music=Music",
            "str", "jellyfin", "Folder names",
            "A2RM folder = folder under the media share, separated by semicolons."),
    Setting("JELLYFIN_VERIFY_MATCH", True, "bool", "jellyfin", "Check Jellyfin's match",
            "After the scan, check Jellyfin matched the same movie or show A2RM ripped."),

    Setting("WRITE_NFO", True, "bool", "jellyfin", "Write .nfo files with the TMDb id",
            "Put a minimal movie.nfo / tvshow.nfo (title, year, TMDb and IMDb ids) in each movie or show folder "
            "A2RM files, so Jellyfin matches exactly that film. Rewritten when you change the title; NFO files "
            "A2RM didn't write are left alone."),
    Setting("TMM_URL", "", "str", "jellyfin", "tinyMediaManager address",
            "Optional: tinyMediaManager's HTTP API (e.g. http://tmm-host:7878) to update and scrape new items "
            "after A2RM files one. Empty = off."),
    Setting("TMM_API_KEY", "", "secret", "jellyfin", "tinyMediaManager API key",
            "From tinyMediaManager: Settings > General > HTTP API."),

    # Housekeeping
    Setting("DB_BACKUP_ENABLED", True, "bool", "housekeeping", "Back up the database daily", ""),
    Setting("DB_BACKUP_TIME", "03:00", "time", "housekeeping", "Backup time", "24-hour time, HH:MM."),
    Setting("DB_BACKUP_KEEP", 14, "int", "housekeeping", "Backups to keep", ""),
    Setting("DB_BACKUP_DIR", "", "str", "housekeeping", "Backup folder",
            "Empty = a backups folder next to the database."),
    Setting("CLEANUP_ENABLED", True, "bool", "housekeeping", "Clean up daily",
            "Remove leftover raw and transcode folders that no job is using."),
    Setting("CLEANUP_LEFTOVER_DAYS", 3, "int", "housekeeping", "Leftovers older than (days)", ""),
    Setting("CLEANUP_FAILED_DUPLICATE_JOBS", True, "bool", "housekeeping", "Remove superseded failed jobs",
            "Delete failed jobs from the database once the same disc has been ripped successfully."),
    Setting("DAILY_SUMMARY_ENABLED", True, "bool", "housekeeping", "Daily summary",
            "One notification a day: what got ripped, what's unidentified and what failed."),
    Setting("DAILY_SUMMARY_TIME", "08:00", "time", "housekeeping", "Summary time", "24-hour time, HH:MM."),
    Setting("HEALTH_CHECK_DAYS", 7, "int", "housekeeping", "Library health check every (days)",
            "Check every video file in the completed folder: empty or unfinalized files, files ffprobe can't "
            "read or without video, movies far from TMDb's runtime, probable duplicates. Read-only; never "
            "while a disc rips or transcodes. Results on Settings > Automation > Library health and in the "
            "daily summary. 0 = off."),
    Setting("HEALTH_CHECK_TIME", "04:00", "time", "housekeeping", "Health check time", "24-hour time, HH:MM."),
    Setting("HEALTH_CHECK_DECODE", False, "bool", "housekeeping", "Also decode a few seconds",
            "Decode 5 seconds from the middle of each file to catch damaged video (slower: a few seconds "
            "per file)."),
)

BY_KEY = {setting.key: setting for setting in SCHEMA}

# ISO 639-2 codes for the language drop-downs (HandBrake and MakeMKV use these)
LANGUAGES = (
    ("eng", "English"), ("fra", "French"), ("deu", "German"), ("spa", "Spanish"), ("ita", "Italian"),
    ("por", "Portuguese"), ("nld", "Dutch"), ("swe", "Swedish"), ("nor", "Norwegian"), ("dan", "Danish"),
    ("fin", "Finnish"), ("isl", "Icelandic"), ("pol", "Polish"), ("ces", "Czech"), ("slk", "Slovak"),
    ("hun", "Hungarian"), ("ron", "Romanian"), ("bul", "Bulgarian"), ("hrv", "Croatian"), ("srp", "Serbian"),
    ("slv", "Slovenian"), ("ell", "Greek"), ("tur", "Turkish"), ("rus", "Russian"), ("ukr", "Ukrainian"),
    ("heb", "Hebrew"), ("ara", "Arabic"), ("fas", "Persian"), ("hin", "Hindi"), ("tam", "Tamil"),
    ("tel", "Telugu"), ("tha", "Thai"), ("vie", "Vietnamese"), ("ind", "Indonesian"), ("msa", "Malay"),
    ("fil", "Filipino"), ("jpn", "Japanese"), ("kor", "Korean"), ("zho", "Chinese"), ("cat", "Catalan"),
    ("eus", "Basque"), ("glg", "Galician"), ("est", "Estonian"), ("lav", "Latvian"), ("lit", "Lithuanian"),
    ("zxx", "No language"), ("und", "Undetermined"),
)
# Bibliographic codes some discs use, and their ISO 639-2/T equivalent
LANGUAGE_ALIASES = {"fre": "fra", "ger": "deu", "dut": "nld", "cze": "ces", "slo": "slk", "rum": "ron",
                    "gre": "ell", "per": "fas", "may": "msa", "chi": "zho", "baq": "eus", "ice": "isl"}


def language_code(code):
    """ISO 639-2/T for a code that may be bibliographic (MakeMKV reports fre, ger, ...)"""
    code = str(code or "").strip().lower()
    return LANGUAGE_ALIASES.get(code, code)


def language_choices(value):
    """
    (code, "Name (code)") for a drop-down: the chosen languages first (so they're visible in a
    multi-select), then the rest; codes in the setting that aren't in the list are kept
    """
    chosen = [code for code in str(value or "").split(",") if code]
    names = dict(LANGUAGES)
    first = [(code, f"{names[code]} ({code})" if code in names else code) for code in chosen]
    rest = [(code, f"{name} ({code})") for code, name in LANGUAGES if code not in chosen]
    return first + rest


SECRET_KEYS = tuple(s.key for s in SCHEMA if s.kind == "secret")


def _coerce_languages(setting, value):
    if isinstance(value, (list, tuple)):
        value = ",".join(str(part) for part in value)
    codes = []
    for part in str(value).split(","):
        code = language_code(part)
        if code and code not in codes:
            codes.append(code)
    return codes[0] if setting.kind == "lang" and codes else ",".join(codes)


def coerce(setting, value):
    """Turn a value from arm.yaml or a form into the setting's type"""
    if value is None or value == "None":
        value = setting.default
    if setting.kind == "bool":
        if isinstance(value, str):
            return value.strip().lower() in ("1", "true", "yes", "on")
        return bool(value)
    if setting.kind == "int":
        try:
            return int(str(value).strip())
        except ValueError:
            return setting.default
    if setting.kind == "choice":
        value = str(value).strip().lower()
        return value if value in setting.choices else setting.default
    if setting.kind == "time":
        value = str(value).strip()
        try:
            hours, minutes = (int(part) for part in value.split(":"))
            if 0 <= hours < 24 and 0 <= minutes < 60:
                return f"{hours:02d}:{minutes:02d}"
        except ValueError:
            pass
        return setting.default
    if setting.kind in ("lang", "langs"):
        return _coerce_languages(setting, value)
    return str(value).strip()


def get(key):
    """Current value of an automation setting"""
    import arm.config.config as cfg
    setting = BY_KEY[key]
    return coerce(setting, cfg.arm_config.get(key, setting.default))


def languages(key):
    """A langs setting as a list"""
    return [part for part in get(key).split(",") if part]


def ntfy_enabled():
    return bool(get("NTFY_SERVER") and get("NTFY_TOPIC"))


def jellyfin_enabled():
    return bool(get("JELLYFIN_URL") and get("JELLYFIN_API_KEY"))
