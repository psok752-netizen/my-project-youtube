import os
import random
import threading
import time
from collections import deque
from flask import Flask, jsonify, render_template, request, send_from_directory

# Import ពីឯកសារ Tiktokbot.py របស់អ្នក
import Tiktokbot as bot

app = Flask(__name__)

# State រួមសម្រាប់គ្រប់គ្រង Bot
state_lock = threading.Lock()
bot_state = {
    "running": False,
    "round": 0,
    "total_threads": 3,
    "target_urls": [
        "https://youtu.be/-pBgqGwGppM?si=oSw6n6KFIZj12Kvc"
    ],
    "url_index": 0,
    "logs": deque(maxlen=150),
}

stop_event = threading.Event()
manager_thread = None

USER_AGENTS_POOL = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36",
]


def add_log(msg):
    timestamp = time.strftime("%H:%M:%S")
    line = f"[{timestamp}] {msg}"
    print(line)
    with state_lock:
        bot_state["logs"].append(line)


def get_next_target_url():
    with state_lock:
        urls = [u.strip() for u in bot_state["target_urls"] if u.strip()]
        if not urls:
            return None
        idx = bot_state["url_index"] % len(urls)
        bot_state["url_index"] += 1
        return urls[idx]


def bot_manager_loop():
    round_count = 1
    backoff_delay = 10
    add_log("🚀 ចាប់ផ្តើមដំណើរការ Bot Manager...")

    while not stop_event.is_set():
        with state_lock:
            bot_state["round"] = round_count
            total_threads = bot_state["total_threads"]
            has_urls = len([u for u in bot_state["target_urls"] if u.strip()]) > 0

        if not has_urls:
            add_log("⚠️ មិនទាន់មាន Target TikTok URL ទេ! រង់ចាំ 5 វិនាទី...")
            if stop_event.wait(5):
                break
            continue

        if not os.path.exists(bot.PROXY_FILE):
            add_log(f"❌ រកមិនឃើញ '{bot.PROXY_FILE}' ទេ! រង់ចាំ 15 វិនាទី...")
            if stop_event.wait(15):
                break
            continue

        add_log(f"⚡ ជុំទី {round_count} — កំពុងជ្រើសរើស Proxy ({total_threads} threads)...")

        initial_proxies = []
        used_in_init = set()
        for _ in range(total_threads):
            p = bot.pick_next_proxy(bot.PROXY_FILE, exclude=used_in_init)
            if p:
                initial_proxies.append(p)
                used_in_init.add(p)

        if not initial_proxies:
            add_log("⏳ គ្មាន Proxy ទំនេរទេ — រង់ចាំ 20 វិនាទី...")
            if stop_event.wait(20):
                break
            continue

        threads_list = []
        for i, proxy in enumerate(initial_proxies):
            if stop_event.is_set():
                break

            target_url = get_next_target_url()
            if not target_url:
                break

            add_log(f"🎯 [Thread {i + 1}] Target: {target_url} | Proxy: {proxy}")
            agent = USER_AGENTS_POOL[i % len(USER_AGENTS_POOL)]
            t = threading.Thread(
                target=bot.worker_slot,
                args=(i + 1, target_url, agent, proxy, 2),
                daemon=True,
            )
            threads_list.append(t)
            t.start()

            if stop_event.wait(random.uniform(6, 10)):
                break

        for t in threads_list:
            t.join()

        if stop_event.is_set():
            break

        still_available = bot.pick_next_proxy(bot.PROXY_FILE, exclude=set())
        if not still_available:
            backoff_delay = min(backoff_delay * 2, 180)
            add_log(f"⏳ Proxy ជាប់ cooldown ច្រើន — សម្រាក {backoff_delay} វិនាទី...")
            if stop_event.wait(backoff_delay):
                break
        else:
            backoff_delay = 10
            add_log("✅ ចប់ជុំទី " + str(round_count) + " — សម្រាក 10 វិនាទីមុនជុំបន្ទាប់...")
            if stop_event.wait(10):
                break

        round_count += 1

    with state_lock:
        bot_state["running"] = False
    add_log("🛑 Bot ត្រូវបានបញ្ឈប់រួចរាល់។")


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/crimson-eye-background")
def crimson_eye_background():
    eye_dir = os.path.join(app.root_path, "crimson-ascii-eye-main")
    return send_from_directory(eye_dir, "index.html")


@app.route("/api/status", methods=["GET"])
def api_status():
    proxy_count = 0
    if os.path.exists(bot.PROXY_FILE):
        with open(bot.PROXY_FILE, "r", encoding="utf-8") as f:
            proxy_count = sum(1 for line in f if line.strip() and not line.strip().startswith("#"))

    with state_lock:
        return jsonify({
            "running": bot_state["running"],
            "round": bot_state["round"],
            "total_threads": bot_state["total_threads"],
            "target_urls": bot_state["target_urls"],
            "proxy_count": proxy_count,
            "logs": list(bot_state["logs"]),
        })


@app.route("/api/urls", methods=["POST"])
def api_update_urls():
    data = request.get_json(silent=True) or {}
    raw_urls = data.get("urls", [])
    cleaned = []
    for u in raw_urls:
        u_str = str(u).strip()
        if u_str and u_str not in cleaned:
            cleaned.append(u_str)

    with state_lock:
        bot_state["target_urls"] = cleaned
        bot_state["url_index"] = 0

    add_log(f"💾 បានរក្សាទុក Target URLs ចំនួន {len(cleaned)} តំណ។")
    return jsonify({"ok": True, "target_urls": cleaned})


@app.route("/api/start", methods=["POST"])
def api_start():
    global manager_thread
    data = request.get_json(silent=True) or {}
    threads = int(data.get("total_threads", 3))
    threads = max(1, min(threads, 6))

    with state_lock:
        if bot_state["running"]:
            return jsonify({"ok": False, "message": "Bot កំពុងដំណើរការរួចហើយ"})
        if not bot_state["target_urls"]:
            return jsonify({"ok": False, "message": "សូមបញ្ចូល TikTok URL យ៉ាងតិច ១ ជាមុនសិន"})

        bot_state["total_threads"] = threads
        bot_state["running"] = True

    stop_event.clear()
    manager_thread = threading.Thread(target=bot_manager_loop, daemon=True)
    manager_thread.start()
    return jsonify({"ok": True})


@app.route("/api/stop", methods=["POST"])
def api_stop():
    stop_event.set()
    add_log("⏸️ កំពុងបញ្ឈប់ Bot (រង់ចាំ thread បច្ចុប្បន្នបិទ Chrome ឱ្យស្អាត)...")
    return jsonify({"ok": True})


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False)