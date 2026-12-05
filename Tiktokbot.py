import glob
import os
import random
import shutil
import tempfile
import threading
import time
import undetected_chromedriver as uc
from selenium.webdriver.common.by import By

PROXY_FILE = "proxies.txt"
CHROME_PATH = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
USE_HEADLESS = False

WATCH_RATIO = 0.85
MIN_WATCH_SECONDS = 25
MAX_WATCH_SECONDS = 180

DEVICE_PROFILES = [
    {
        "name": "Windows Chrome",
        "is_mobile": False,
        "width": 1366,
        "height": 768,
        "ua": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    },
    {
        "name": "Android Chrome",
        "is_mobile": True,
        "width": 412,
        "height": 915,
        "ua": "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36",
    },
    {
        "name": "iOS Safari/Chrome",
        "is_mobile": True,
        "width": 390,
        "height": 844,
        "ua": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_6 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) CriOS/131.0.0.0 Mobile/15E148 Safari/604.1",
    },
]

driver_lock = threading.Lock()
cooldown_lock = threading.Lock()
file_lock = threading.Lock()
proxy_cooldowns = {}


def parse_proxy(raw_proxy):
    s = raw_proxy.strip()
    user = None
    password = None

    if "@" in s:
        creds, hostport = s.rsplit("@", 1)
        if ":" in creds:
            user, password = creds.split(":", 1)
    else:
        hostport = s

    if ":" not in hostport:
        raise ValueError(f"ទម្រង់ Proxy មិនត្រឹមត្រូវ៖ {raw_proxy}")

    host, port = hostport.rsplit(":", 1)
    return {
        "raw": s,
        "host": host.strip(),
        "port": port.strip(),
        "user": user,
        "pass": password,
    }


def create_proxy_auth_extension(ext_dir, host, port, user, password):
    os.makedirs(ext_dir, exist_ok=True)

    manifest_json = """
{
    "version": "1.0.0",
    "manifest_version": 2,
    "name": "Proxy Auth Extension",
    "permissions": [
        "proxy",
        "tabs",
        "unlimitedStorage",
        "storage",
        "<all_urls>",
        "webRequest",
        "webRequestBlocking"
    ],
    "background": {
        "scripts": ["background.js"]
    },
    "minimum_chrome_version": "22.0.0"
}
"""

    background_js = f"""
var config = {{
    mode: "fixed_servers",
    rules: {{
        singleProxy: {{
            scheme: "http",
            host: "{host}",
            port: parseInt({port})
        }},
        bypassList: ["localhost"]
    }}
}};

chrome.proxy.settings.set({{value: config, scope: "regular"}}, function() {{}});

function callbackFn(details) {{
    return {{
        authCredentials: {{
            username: "{user}",
            password: "{password}"
        }}
    }};
}}

chrome.webRequest.onAuthRequired.addListener(
    callbackFn,
    {{urls: ["<all_urls>"]}},
    ['blocking']
);
"""

    with open(os.path.join(ext_dir, "manifest.json"), "w", encoding="utf-8") as f:
        f.write(manifest_json.strip())

    with open(os.path.join(ext_dir, "background.js"), "w", encoding="utf-8") as f:
        f.write(background_js.strip())


def apply_device_profile(driver, profile):
    driver.set_window_size(profile["width"], profile["height"])
    try:
        driver.execute_cdp_cmd(
            "Emulation.setDeviceMetricsOverride",
            {
                "width": profile["width"],
                "height": profile["height"],
                "deviceScaleFactor": 2.5 if profile["is_mobile"] else 1.0,
                "mobile": profile["is_mobile"],
            },
        )
        driver.execute_cdp_cmd(
            "Emulation.setTouchEmulationEnabled",
            {"enabled": profile["is_mobile"]},
        )
    except Exception:
        pass


def ensure_video_playing(driver, thread_id):
    try:
        played = driver.execute_script(
            """
            const videos = Array.from(document.querySelectorAll('video'));
            if (!videos.length) return false;
            let anyPlaying = false;
            for (const v of videos) {
                v.muted = true;
                if (v.paused) {
                    v.play().catch(() => {});
                }
                if (!v.paused && v.readyState >= 2) {
                    anyPlaying = true;
                }
            }
            return anyPlaying;
            """
        )
        if played:
            print(f"▶️ [Thread {thread_id}] វីដេអូ YouTube កំពុង play ធម្មតា។")
    except Exception:
        pass


def get_video_duration(driver):
    try:
        duration = driver.execute_script(
            """
            const v = document.querySelector('video');
            if (!v) return null;
            const d = v.duration;
            if (typeof d !== 'number' || !Number.isFinite(d) || d <= 0) return null;
            return d;
            """
        )
        return float(duration) if duration is not None else None
    except Exception:
        return None


def compute_watch_time(driver, thread_id):
    duration = get_video_duration(driver)
    if duration is None:
        fallback = random.randint(30, 60)
        print(f"⏱️ [Thread {thread_id}] រកមិនឃើញ duration ច្បាស់ -> ប្រើ {fallback}s")
        return fallback

    target = duration * WATCH_RATIO + random.uniform(-5.0, 5.0)
    clamped = int(max(MIN_WATCH_SECONDS, min(MAX_WATCH_SECONDS, min(duration, target))))
    print(f"⏱️ [Thread {thread_id}] ប្រវែងវីដេអូ: {duration:.1f}s -> កំណត់មើល {clamped}s")
    return clamped


def human_micro_scroll(driver):
    try:
        delta = random.choice([-120, 120, 180, 240])
        driver.execute_script(f"window.scrollBy({{top: {delta}, behavior: 'smooth'}});")
    except Exception:
        pass


def cleanup_temp_artifacts(driver=None, ext_dir=None):
    if driver:
        try:
            driver.quit()
        except Exception:
            pass
        try:
            profile_dir = getattr(driver, "user_data_dir", None)
            if profile_dir and os.path.exists(profile_dir):
                shutil.rmtree(profile_dir, ignore_errors=True)
        except Exception:
            pass

    if ext_dir and os.path.exists(ext_dir):
        try:
            shutil.rmtree(ext_dir, ignore_errors=True)
        except Exception:
            pass

    temp_root = tempfile.gettempdir()
    patterns = [
        os.path.join(temp_root, "proxy_auth_t*"),
        os.path.join(temp_root, "scoped_dir*"),
        os.path.join(temp_root, ".com.google.Chrome*"),
    ]
    for pattern in patterns:
        for path in glob.glob(pattern):
            try:
                if os.path.isdir(path):
                    shutil.rmtree(path, ignore_errors=True)
                elif os.path.isfile(path):
                    os.remove(path)
            except Exception:
                pass


def is_proxy_available(proxy):
    now = time.time()
    with cooldown_lock:
        return now >= proxy_cooldowns.get(proxy, 0)


def penalize_proxy(proxy, cooldown_seconds=900, reason=""):
    with cooldown_lock:
        proxy_cooldowns[proxy] = time.time() + cooldown_seconds
    extra = f" ({reason})" if reason else ""
    print(f"🧊 [Proxy Cooldown] ផ្អាក Proxy {proxy} រយៈពេល {cooldown_seconds} វិនាទី{extra}")


def skip_youtube_ads(driver, thread_id):
    """រកមើល និងចុចប៊ូតុង Skip Ad របស់ YouTube បើមាន"""
    selectors = [
        "button.ytp-skip-ad-button",
        "button.ytp-ad-skip-button",
        "button.ytp-ad-skip-button-modern",
        ".ytp-ad-skip-button-container button",
    ]
    try:
        for css in selectors:
            buttons = driver.find_elements(By.CSS_SELECTOR, css)
            for btn in buttons:
                if btn.is_displayed() and btn.is_enabled():
                    driver.execute_script("arguments[0].click();", btn)
                    print(f"⏭️ [Thread {thread_id}] បានចុច Skip Ad លើ YouTube!")
                    time.sleep(1)
                    return True

        xpath_btns = driver.find_elements(
            By.XPATH,
            "//button[contains(translate(., 'SKIP', 'skip'), 'skip') and contains(@class, 'ytp')]",
        )
        for btn in xpath_btns:
            if btn.is_displayed() and btn.is_enabled():
                driver.execute_script("arguments[0].click();", btn)
                print(f"⏭️ [Thread {thread_id}] បានចុច Skip Ad (XPath)!")
                time.sleep(1)
                return True
    except Exception:
        pass
    return False


def dismiss_youtube_popups(driver):
    button_texts = [
        "Accept all",
        "Reject all",
        "I agree",
        "No thanks",
        "Dismiss",
    ]
    try:
        for label in button_texts:
            candidates = driver.find_elements(
                By.XPATH,
                f"//button[normalize-space()='{label}'] | //yt-button-shape//button[normalize-space()='{label}']",
            )
            for el in candidates:
                try:
                    if el.is_displayed():
                        driver.execute_script("arguments[0].click();", el)
                        print(f"⏭️ [YouTube Modal] បានចុច '{label}'")
                        time.sleep(1)
                        return True
                except Exception:
                    continue
    except Exception:
        pass
    return False


def is_region_blocked(driver):
    try:
        current_url = (driver.current_url or "").lower()
        body_text = ""
        try:
            body_text = (driver.find_element(By.TAG_NAME, "body").text or "").lower()
        except Exception:
            pass

        block_signals = [
            "this video is not available in your country",
            "video unavailable",
            "not available in your region",
        ]
        if any(sig in body_text for sig in block_signals) and len(driver.find_elements(By.TAG_NAME, "video")) == 0:
            return True
        if "consent.youtube.com" in current_url and "not available" in body_text:
            return True
        return False
    except Exception:
        return False


def has_page_error(driver):
    try:
        current_url = (driver.current_url or "").lower()
        title = (driver.title or "").lower()
        body_text = ""
        try:
            body_text = (driver.find_element(By.TAG_NAME, "body").text or "").lower()
        except Exception:
            pass

        error_signals = [
            "err_empty_response",
            "this page isn’t working",
            "this page isn't working",
            "didn’t send any data",
            "didn't send any data",
            "err_connection_timed_out",
            "err_proxy_connection_failed",
            "err_tunnel_connection_failed",
            "err_name_not_resolved",
            "privacy error",
            "your connection is not private",
            "err_cert_",
        ]

        if current_url.startswith("chrome-error://"):
            return True
        if any(sig in title for sig in error_signals):
            return True
        if any(sig in body_text for sig in error_signals):
            return True
        return False
    except Exception:
        return False


def looks_like_captcha(driver):
    try:
        current_url = (driver.current_url or "").lower()
        url_signals = ["/sorry", "/captcha", "verify", "challenge"]
        if any(sig in current_url for sig in url_signals):
            return True

        videos = driver.find_elements(By.TAG_NAME, "video")
        body_text = ""
        try:
            body_text = (driver.find_element(By.TAG_NAME, "body").text or "").lower()
        except Exception:
            pass

        strong_text_signals = [
            "unusual traffic from your computer network",
            "confirm you're not a bot",
            "verify to continue",
            "too many requests",
        ]
        if any(sig in body_text for sig in strong_text_signals):
            return True

        if len(videos) == 0 and ("captcha" in body_text or "security check" in body_text):
            return True

        return False
    except Exception:
        return False


def is_youtube_content_loaded(driver):
    try:
        current_url = (driver.current_url or "").lower()
        if "youtube.com" not in current_url and "youtu.be" not in current_url and "m.youtube.com" not in current_url:
            return False

        videos = driver.find_elements(By.TAG_NAME, "video")
        if len(videos) > 0:
            return True

        players = driver.find_elements(By.CSS_SELECTOR, "#movie_player, ytd-player")
        if len(players) > 0:
            return True

        body_text = (driver.find_element(By.TAG_NAME, "body").text or "").strip()
        return len(body_text) > 50
    except Exception:
        return False


def pick_next_proxy(file_path=PROXY_FILE, exclude=None):
    exclude = exclude or set()
    if not os.path.exists(file_path):
        return None

    with file_lock:
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                raw_proxies = [
                    line.strip()
                    for line in f
                    if line.strip() and not line.strip().startswith("#")
                ]
        except Exception as e:
            print(f"❌ មិនអាចអាន file '{file_path}' បានទេ៖ {e}")
            return None

    eligible = [p for p in raw_proxies if p not in exclude and is_proxy_available(p)]
    if not eligible:
        return None
    return random.choice(eligible)


def run_single_attempt(thread_id, video_url, profile, proxy):
    print(f"🚀 [Thread {thread_id}] [{profile['name']}] Proxy: {proxy}")

    ext_dir = None
    driver = None
    try:
        p = parse_proxy(proxy)
        options = uc.ChromeOptions()
        if USE_HEADLESS:
            options.add_argument("--headless=new")

        options.add_argument("--mute-audio")
        options.add_argument("--disable-blink-features=AutomationControlled")
        options.add_argument("--no-first-run")
        options.add_argument("--no-default-browser-check")
        options.add_argument(f"user-agent={profile['ua']}")

        if p["user"] and p["pass"]:
            ext_dir = tempfile.mkdtemp(prefix=f"proxy_auth_t{thread_id}_")
            create_proxy_auth_extension(ext_dir, p["host"], p["port"], p["user"], p["pass"])
            options.add_argument(f"--load-extension={ext_dir}")
        else:
            options.add_argument(f"--proxy-server=http://{p['host']}:{p['port']}")

        if os.path.exists(CHROME_PATH):
            options.binary_location = CHROME_PATH

        with driver_lock:
            driver = uc.Chrome(options=options, use_subprocess=True)
            apply_device_profile(driver, profile)
            time.sleep(random.uniform(3.5, 5.5))

        driver.set_page_load_timeout(45)
        try:
            driver.get(video_url)
        except Exception as nav_err:
            print(f"⏳ [Thread {thread_id}] load យឺត ({nav_err})...")

        for _ in range(5):
            time.sleep(2.5)
            if has_page_error(driver) or looks_like_captcha(driver) or is_region_blocked(driver):
                break
            if is_youtube_content_loaded(driver) and get_video_duration(driver) is not None:
                break

        if is_region_blocked(driver):
            penalize_proxy(proxy, cooldown_seconds=3600, reason="Region Blocked")
            return "retry"

        if has_page_error(driver):
            penalize_proxy(proxy, cooldown_seconds=600, reason="Page Error")
            return "retry"

        if looks_like_captcha(driver):
            penalize_proxy(proxy, cooldown_seconds=900, reason="CAPTCHA")
            return "retry"

        skip_youtube_ads(driver, thread_id)
        dismiss_youtube_popups(driver)
        ensure_video_playing(driver, thread_id)
        human_micro_scroll(driver)

        time.sleep(2)
        skip_youtube_ads(driver, thread_id)
        dismiss_youtube_popups(driver)
        time.sleep(1)

        if not is_youtube_content_loaded(driver):
            penalize_proxy(proxy, cooldown_seconds=300, reason="Incomplete Load")
            return "retry"

        watch_time = compute_watch_time(driver, thread_id)
        print(f"📺 [Thread {thread_id}] មើល {watch_time}s...")

        elapsed = 0
        step = 5
        while elapsed < watch_time:
            time.sleep(min(step, watch_time - elapsed))
            elapsed += step

            if is_region_blocked(driver):
                penalize_proxy(proxy, cooldown_seconds=3600, reason="Region Blocked")
                return "retry"

            if has_page_error(driver):
                penalize_proxy(proxy, cooldown_seconds=600, reason="Mid-watch Error")
                return "retry"

            if looks_like_captcha(driver):
                penalize_proxy(proxy, cooldown_seconds=900, reason="Mid-watch CAPTCHA")
                return "retry"

            skip_youtube_ads(driver, thread_id)
            dismiss_youtube_popups(driver)
            if elapsed % 10 == 0:
                ensure_video_playing(driver, thread_id)
            if elapsed % 15 == 0:
                human_micro_scroll(driver)

        print(f"✅ [Thread {thread_id}] រួចរាល់ជាមួយ Proxy {proxy}!")
        return "success"

    except Exception as e:
        print(f"⚠️ [Thread {thread_id}] {e}")
        penalize_proxy(proxy, cooldown_seconds=300, reason="Exception/Timeout")
        return "retry"

    finally:
        cleanup_temp_artifacts(driver=driver, ext_dir=ext_dir)


def worker_slot(thread_id, video_url, profile, initial_proxy, max_retries=2):
    tried_proxies = set()
    current_proxy = initial_proxy

    for attempt in range(max_retries + 1):
        if not current_proxy:
            return

        tried_proxies.add(current_proxy)
        status = run_single_attempt(thread_id, video_url, profile, current_proxy)

        if status == "success":
            return

        if attempt < max_retries:
            next_proxy = pick_next_proxy(PROXY_FILE, exclude=tried_proxies)
            if next_proxy:
                current_proxy = next_proxy
                time.sleep(random.uniform(3, 6))
            else:
                return


if __name__ == "__main__":
    target_video = "https://youtu.be/-pBgqGwGppM?si=oSw6n6KFIZj12Kvc"
    total_threads = 3
    round_count = 1
    backoff_delay = 10

    while True:
        print(f"\n⚡🔄⚡ ================== ជុំទី {round_count} ================== ⚡🔄⚡")

        if not os.path.exists(PROXY_FILE):
            print(f"❌ រកមិនឃើញ file '{PROXY_FILE}' ទេ!")
            time.sleep(30)
            continue

        initial_proxies = []
        used_in_init = set()
        for _ in range(total_threads):
            p = pick_next_proxy(PROXY_FILE, exclude=used_in_init)
            if p:
                initial_proxies.append(p)
                used_in_init.add(p)

        if initial_proxies:
            threads_list = []
            for i, proxy in enumerate(initial_proxies):
                profile = DEVICE_PROFILES[(round_count + i) % len(DEVICE_PROFILES)]
                t = threading.Thread(
                    target=worker_slot,
                    args=(i + 1, target_video, profile, proxy, 2),
                )
                threads_list.append(t)
                t.start()
                time.sleep(random.uniform(6, 10))

            for t in threads_list:
                t.join()

            still_available = pick_next_proxy(PROXY_FILE, exclude=set())
            if not still_available:
                backoff_delay = min(backoff_delay * 2, 180)
                time.sleep(backoff_delay)
            else:
                backoff_delay = 10
                time.sleep(10)

            round_count += 1
        else:
            time.sleep(30)
