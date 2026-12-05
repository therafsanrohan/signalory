"""Centralized English and Bangla localization strings."""

_STRINGS: dict[str, dict[str, str]] = {
    "en": {
        "app_title": "Signalory — ISP Diagnostic",
        "nav_dashboard": "Dashboard",
        "nav_progress": "Live Progress",
        "nav_results": "Results & Findings",
        "nav_history": "History",
        "nav_settings": "Settings",
        "dash_subtitle": "Evidence-based broadband diagnostics for macOS & Windows",
        "dash_mode_label": "Diagnostic Mode",
        "mode_quick": "Quick Diagnosis (Gateway, Latency, DNS, Public IP/CGNAT)",
        "mode_full": "Full Diagnosis (Includes Traceroute, Throughput & Bufferbloat)",
        "start_btn": "Start Diagnostic",
        "cancel_btn": "Cancel",
        "env_header": "Network Environment",
        "env_unavailable": "Network environment details unavailable.",
        "prev_header": "Last Diagnostic Session",
        "prev_empty": "No previous diagnostic sessions recorded.",
        "consent_header": "External Lookups & Bandwidth Consent",
        "consent_ip": (
            "Allow Public IP & ISP/ASN Lookup (sends request to ipify / ipinfo.io; "
            "exposes your public IP; no local IPs or MACs sent)"
        ),
        "consent_tp": (
            "Allow Throughput & Bufferbloat Test (uses Cloudflare Speed Test; "
            "consumes up to ~35 MB of data and may temporarily slow other traffic)"
        ),
        "status_ready": "Ready. Select a mode and click Start Diagnostic.",
        "status_running": "Running diagnostics...",
        "status_cancelling": "Cancelling active diagnostics...",
        "status_cancelled": "Diagnostic session cancelled.",
        "status_done": "Diagnostic session completed.",
        "status_error": "Diagnostic session encountered an error.",
        "findings_header": "Findings & Evidence",
        "findings_empty": "No findings available yet. Run a diagnostic session first.",
        "results_header": "Diagnostic Measurements",
        "raw_header": "Raw Diagnostic Output (Technical Evidence — Untranslated)",
        "raw_privacy_note": (
            "Privacy Notice: Raw output may contain public/local IPs or route hops. "
            "Review before sharing."
        ),
        "history_header": "Saved Diagnostic History",
        "history_refresh": "Refresh",
        "history_open": "Open Selected",
        "history_empty": "No saved diagnostic sessions found.",
        "history_error": "Failed to load diagnostic history.",
        "settings_header": "Application Settings & Privacy",
        "settings_lang": "Language / ভাষা",
        "settings_privacy_info": (
            "Signalory is local-first. Diagnostic history is stored only on your device "
            "in SQLite. No data is uploaded to any Signalory server, and no network "
            "settings (DNS, routes, router) are ever modified automatically."
        ),
        "settings_clear_history": "Delete All Local History",
        "settings_clear_confirm_title": "Confirm History Deletion",
        "settings_clear_confirm_body": (
            "Are you sure you want to permanently delete all saved diagnostic sessions?"
        ),
        "settings_version": "Application Version",
    },
    "bn": {
        "app_title": "সিগন্যালরি — আইএসপি ডায়াগনস্টিক",
        "nav_dashboard": "ড্যাশবোর্ড",
        "nav_progress": "চলমান অবস্থা",
        "nav_results": "ফলাফল ও বিশ্লেষণ",
        "nav_history": "পূর্বের ফলাফল",
        "nav_settings": "সেটিংস",
        "dash_subtitle": "প্রমাণভিত্তিক ব্রডব্যান্ড নেটওয়ার্ক ডায়াগনস্টিকস",
        "dash_mode_label": "ডায়াগনস্টিক মোড",
        "mode_quick": "দ্রুত পরীক্ষা (গেটওয়ে, ল্যাটেন্সি, ডিএনএস, পাবলিক আইপি)",
        "mode_full": "সম্পূর্ণ পরীক্ষা (ট্রেসরুট, স্পিড ও বাফারব্লোট সহ)",
        "start_btn": "পরীক্ষা শুরু করুন",
        "cancel_btn": "বাতিল করুন",
        "env_header": "নেটওয়ার্ক পরিবেশ",
        "env_unavailable": "নেটওয়ার্ক পরিবেশের তথ্য পাওয়া যায়নি।",
        "prev_header": "সর্বশেষ ডায়াগনস্টিক সেশন",
        "prev_empty": "কোনো পূর্ববর্তী ডায়াগনস্টিক সেশন নেই।",
        "consent_header": "বাহ্যিক অনুসন্ধান ও ব্যান্ডউইথ সম্মতি",
        "consent_ip": (
            "পাবলিক আইপি ও আইএসপি তথ্য দেখুন (ipify / ipinfo.io-তে অনুরোধ যাবে; "
            "আপনার পাবলিক আইপি দৃশ্যমান হবে; লোকাল আইপি বা ম্যাক পাঠানো হবে না)"
        ),
        "consent_tp": (
            "স্পিড ও বাফারব্লোট পরীক্ষা করুন (Cloudflare ব্যবহার করে; ~৩৫ এমবি পর্যন্ত ডেটা খরচ হতে পারে)"
        ),
        "status_ready": "প্রস্তুত। মোড নির্বাচন করে পরীক্ষা শুরু করুন।",
        "status_running": "নেটওয়ার্ক পরীক্ষা চলছে...",
        "status_cancelling": "পরীক্ষা বাতিল করা হচ্ছে...",
        "status_cancelled": "পরীক্ষা বাতিল করা হয়েছে।",
        "status_done": "পরীক্ষা সম্পন্ন হয়েছে।",
        "status_error": "পরীক্ষায় একটি ত্রুটি হয়েছে।",
        "findings_header": "প্রাপ্ত ফলাফল ও প্রমাণ",
        "findings_empty": "এখনও কোনো ফলাফল নেই। প্রথমে একটি পরীক্ষা চালান।",
        "results_header": "ডায়াগনস্টিক পরিমাপ",
        "raw_header": "র' ডায়াগনস্টিক আউটপুট (কারিগরি প্রমাণ)",
        "raw_privacy_note": (
            "গোপনীয়তা বিজ্ঞপ্তি: র' আউটপুটে পাবলিক/লোকাল আইপি থাকতে পারে। শেয়ার করার আগে দেখে নিন।"
        ),
        "history_header": "সংরক্ষিত ইতিহাস",
        "history_refresh": "রিফ্রেশ",
        "history_open": "নির্বাচিতটি খুলুন",
        "history_empty": "কোনো সংরক্ষিত সেশন পাওয়া যায়নি।",
        "history_error": "ইতিহাস লোড করতে সমস্যা হয়েছে।",
        "settings_header": "অ্যাপ্লিকেশন সেটিংস ও গোপনীয়তা",
        "settings_lang": "ভাষা / Language",
        "settings_privacy_info": (
            "সিগন্যালরি লোকাল-ফার্স্ট। আপনার সব তথ্য কেবল আপনার ডিভাইসে SQLite-এ সংরক্ষিত থাকে। "
            "কোনো সার্ভারে ডেটা পাঠানো হয় না এবং নেটওয়ার্ক সেটিংস পরিবর্তন করা হয় না।"
        ),
        "settings_clear_history": "সব ইতিহাস স্থায়ীভাবে মুছুন",
        "settings_clear_confirm_title": "ইতিহাস মুছে ফেলার নিশ্চিতকরণ",
        "settings_clear_confirm_body": "আপনি কি নিশ্চিত যে সব সংরক্ষিত ডায়াগনস্টিক ইতিহাস মুছে ফেলতে চান?",
        "settings_version": "অ্যাপ্লিকেশন সংস্করণ",
    },
}


def get_strings(language: str) -> dict[str, str]:
    """Return centralized UI strings for `'en'` or `'bn'`."""
    return _STRINGS.get(language, _STRINGS["en"])
