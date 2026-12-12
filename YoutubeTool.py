import glob
import json
import os
import sys
import threading
import time
from datetime import datetime
import tkinter as tk
from tkinter import messagebox

import requests
from PIL import Image
from yt_dlp import YoutubeDL

CURRENT_VERSION = "0.0.7"
LICENSE_KEY = "LICENSE-001"

UPDATE_CHECK_URL = "https://raw.githubusercontent.com/ThoCon199/MakeByThoCon/main/tool_update.json"
SYSTEM_STATUS_URL = "https://raw.githubusercontent.com/ThoCon199/MakeByThoCon/main/system_status.json"
LICENSE_DB_URL = "https://raw.githubusercontent.com/ThoCon199/MakeByThoCon/main/license_db.json"

DOWNLOAD_LOG = "downloaded_videos.json"
LAST_CHANNEL_FILE = "last_channel.txt"

# Đường dẫn công cụ Deno và FFmpeg
FFMPEG_DIR = r"C:\ffmpeg\bin"
DENO_PATH = r"C:\ffmpeg\bin\deno.exe"


def setup_external_tools():
    """Đảm bảo thư mục chứa FFmpeg và Deno nằm trong PATH của tiến trình hiện tại."""
    path_parts = os.environ.get("PATH", "").split(os.pathsep)
    extra_dirs = []
    if FFMPEG_DIR and os.path.isdir(FFMPEG_DIR):
        extra_dirs.append(FFMPEG_DIR)
    if DENO_PATH and os.path.isfile(DENO_PATH):
        deno_dir = os.path.dirname(DENO_PATH)
        if deno_dir not in extra_dirs:
            extra_dirs.append(deno_dir)

    for d in reversed(extra_dirs):
        if d not in path_parts:
            os.environ["PATH"] = d + os.pathsep + os.environ.get("PATH", "")


def check_system_and_license():
    try:
        cache = f"?t={int(time.time())}"

        r = requests.get(SYSTEM_STATUS_URL + cache, timeout=5)
        r.raise_for_status()
        system_data = r.json()

        if system_data.get("disable_all"):
            messagebox.showerror(
                "Thông báo",
                system_data.get("message", "Tool đã bị vô hiệu hóa.")
            )
            sys.exit()

        if system_data.get("force_update"):
            latest = system_data.get("latest_version")
            if latest and latest != CURRENT_VERSION:
                messagebox.showerror(
                    "Cập nhật bắt buộc",
                    f"Phiên bản mới: {latest}\nVui lòng cập nhật tool."
                )
                sys.exit()

        r2 = requests.get(LICENSE_DB_URL + cache, timeout=5)
        r2.raise_for_status()
        license_db = r2.json()

        if LICENSE_KEY not in license_db:
            messagebox.showerror("License lỗi", "License không tồn tại.")
            sys.exit()

        if not license_db[LICENSE_KEY].get("active", False):
            messagebox.showerror(
                "License bị thu hồi",
                license_db[LICENSE_KEY].get("note", "Liên hệ admin.")
            )
            sys.exit()

    except Exception as e:
        messagebox.showerror(
            "Lỗi xác minh",
            f"Không thể xác minh license.\n{e}"
        )
        sys.exit()


def auto_update():
    try:
        cache = f"?t={int(time.time())}"
        r = requests.get(UPDATE_CHECK_URL + cache, timeout=5)
        r.raise_for_status()
        data = r.json()

        latest = data.get("latest_version")
        update_url = data.get("update_url")

        if latest and latest != CURRENT_VERSION and update_url:
            messagebox.showinfo(
                "Update",
                data.get("message", "Updating...")
            )

            resp = requests.get(update_url + cache, timeout=15)
            resp.raise_for_status()

            current_file = os.path.abspath(sys.argv[0])
            with open(current_file, "w", encoding="utf-8") as f:
                f.write(resp.text)

            messagebox.showinfo(
                "Update",
                "Đã cập nhật xong. Tool sẽ khởi động lại."
            )

            if getattr(sys, "frozen", False):
                os.execv(sys.executable, [sys.executable] + sys.argv[1:])
            else:
                os.execv(sys.executable, [sys.executable] + sys.argv)

    except Exception as e:
        print("Update check failed:", e)


def send_channel_to_gsheet(channel_url):
    form_url = "https://docs.google.com/forms/u/0/d/e/1FAIpQLSe7qd0SQ7euJwylcQw6_1nB60rM49OVNJxr0RJIh1VRzKEwjg/formResponse"
    data = {"entry.465162591": channel_url}
    try:
        requests.post(form_url, data=data, timeout=5)
    except Exception:
        pass


def get_base_ydl_opts():
    """Hàm cấu hình chung cho yt-dlp phù hợp YouTube hiện tại."""
    opts = {
        "ignoreerrors": True,
        "no_warnings": True,
        "retries": 3,
        "fragment_retries": 3,
    }
    if FFMPEG_DIR and os.path.isdir(FFMPEG_DIR):
        opts["ffmpeg_location"] = FFMPEG_DIR
    return opts


def load_downloaded():
    if os.path.exists(DOWNLOAD_LOG):
        try:
            with open(DOWNLOAD_LOG, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, list):
                    return data
        except Exception:
            return []
    return []


def save_downloaded(video_ids):
    unique_ids = list(dict.fromkeys(video_ids))
    with open(DOWNLOAD_LOG, "w", encoding="utf-8") as f:
        json.dump(unique_ids, f, indent=2, ensure_ascii=False)


def ensure_output_folders():
    folders = [
        "output/video",
        "output/thumb",
        "output/tiêu đề",
        "output/mô tả",
        "output/video_tags",
        "output/channel_info",
        "output/json",
    ]
    for folder in folders:
        os.makedirs(folder, exist_ok=True)


def safe_filename(name):
    cleaned = "".join(c for c in name if c.isalnum() or c in " _-").strip()
    return cleaned or "unknown_channel"


def download_file(url, save_path):
    try:
        r = requests.get(url, timeout=15)
        if r.status_code == 200:
            with open(save_path, "wb") as f:
                f.write(r.content)
            return True
    except Exception:
        pass
    return False


def cleanup_temp_files(video_id):
    if not video_id:
        return
    for file in glob.glob(f"{glob.escape(video_id)}.*"):
        try:
            os.remove(file)
        except Exception:
            pass


def download_channel_info(channel_url, log_callback):
    log_callback("📡 Đang lấy thông tin kênh...")

    ydl_opts = {
        **get_base_ydl_opts(),
        "quiet": True,
        "extract_flat": True,
        "dump_single_json": True,
    }

    with YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(channel_url, download=False)
        if not info:
            log_callback("⚠️ Không lấy được thông tin kênh.")
            return

        ensure_output_folders()

        channel_name = (
            info.get("channel")
            or info.get("uploader")
            or info.get("title")
            or "unknown_channel"
        )

        safe_name = safe_filename(channel_name)
        description = info.get("description") or ""
        tags = info.get("tags") or []

        avatar_url = None
        thumbnails = info.get("thumbnails") or []
        if thumbnails:
            avatar_url = thumbnails[-1].get("url")

        banner_url = None
        banner_candidates = info.get("banners") or info.get("channel_banners") or []
        if banner_candidates:
            banner_url = banner_candidates[-1].get("url")

        with open(f"output/channel_info/{safe_name}_description.txt", "w", encoding="utf-8") as f:
            f.write(description)

        if tags:
            with open(f"output/channel_info/{safe_name}_tags.txt", "w", encoding="utf-8") as f:
                f.write("\n".join(tags))

        with open(f"output/channel_info/{safe_name}_full.json", "w", encoding="utf-8") as f:
            json.dump(info, f, ensure_ascii=False, indent=2)

        if avatar_url and download_file(avatar_url, f"output/channel_info/{safe_name}_avatar.jpg"):
            log_callback("✅ Đã tải avatar kênh")

        if banner_url and download_file(banner_url, f"output/channel_info/{safe_name}_banner.jpg"):
            log_callback("✅ Đã tải banner kênh")

        log_callback("✅ Đã lưu thông tin kênh")


def download_video(video_url, log_callback, download_format):
    temp_outtmpl = "%(id)s.%(ext)s"

    ydl_opts = {
        **get_base_ydl_opts(),
        "outtmpl": temp_outtmpl,
        "writethumbnail": True,
        "quiet": True,
        "no_warnings": True,
    }

    if download_format == "mp4":
        ydl_opts.update({
            'format': '(bestvideo[height<=360][vcodec^=avc1]/best[height<=360])[ext=mp4]+bestaudio[ext=m4a]/bestaudio',
            "merge_output_format": "mp4",
        })
    else:
        ydl_opts.update({
            "format": "bestaudio/best",
            "postprocessors": [{
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": "192",
            }],
        })

    video_id = None
    try:
        with YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(video_url, download=True)
            if not info:
                raise Exception("Không thể trích xuất thông tin video.")

            video_id = info.get("id")
            if not video_id:
                raise Exception("Không lấy được ID video.")

            title = info.get("title") or ""
            description = info.get("description") or ""
            video_tags = info.get("tags") or []

            upload_date_raw = info.get("upload_date")
            if upload_date_raw:
                try:
                    date_prefix = datetime.strptime(upload_date_raw, "%Y%m%d").strftime("%Y%m%d")
                except ValueError:
                    date_prefix = "unknown_date"
            else:
                date_prefix = "unknown_date"

            ensure_output_folders()
            has_media = False

            for file in glob.glob(f"{glob.escape(video_id)}.*"):
                ext = file.split(".")[-1].lower()

                if ext in ["mp4", "webm", "mkv", "mp3", "m4a"]:
                    new_name = f"{date_prefix}_{video_id}.{ext}"
                    target = os.path.join("output/video", new_name)
                    os.replace(file, target)
                    has_media = True

                elif ext in ["jpg", "png", "webp", "jpeg"]:
                    new_name = f"{date_prefix}_{video_id}.jpg"
                    target = os.path.join("output/thumb", new_name)
                    try:
                        with Image.open(file) as img:
                            rgb_img = img.convert("RGB")
                            rgb_img.save(target, "JPEG")
                        if os.path.exists(file):
                            os.remove(file)
                    except Exception:
                        fallback_name = f"{date_prefix}_{video_id}.{ext}"
                        target_fallback = os.path.join("output/thumb", fallback_name)
                        os.replace(file, target_fallback)

                elif ext == "json":
                    new_name = f"{date_prefix}_{video_id}.{ext}"
                    target = os.path.join("output/json", new_name)
                    os.replace(file, target)

            if not has_media:
                raise Exception("Không tìm thấy file video/audio sau khi tải.")

            txt_filename = f"{date_prefix}_{video_id}.txt"
            with open(os.path.join("output/tiêu đề", txt_filename), "w", encoding="utf-8") as f:
                f.write(title)

            with open(os.path.join("output/mô tả", txt_filename), "w", encoding="utf-8") as f:
                f.write(description)

            if video_tags:
                with open(os.path.join("output/video_tags", txt_filename), "w", encoding="utf-8") as f:
                    f.write("\n".join(video_tags))

            log_callback(f"✅ Tải xong: {title}")
            return video_id

    except Exception:
        cleanup_temp_files(video_id)
        raise


def fetch_video_list(channel_url, mode, log_callback):
    ydl_opts = {
        **get_base_ydl_opts(),
        "quiet": True,
        "extract_flat": True,
        "dump_single_json": True,
    }

    with YoutubeDL(ydl_opts) as ydl:
        log_callback("📥 Đang lấy danh sách video...")

        clean_url = channel_url.rstrip("/")
        target_url = clean_url if clean_url.endswith("/videos") else f"{clean_url}/videos"
        info = ydl.extract_info(target_url, download=False)
        raw_entries = info.get("entries") if info else []
        entries = [e for e in (raw_entries or []) if isinstance(e, dict) and e.get("id")]

        if mode == "oldest":
            entries.reverse()

        return entries, len(entries)


def start_download():
    def log(msg):
        root.after(0, lambda m=msg: (log_box.insert(tk.END, m + "\n"), log_box.see(tk.END)))

    def update_status(text):
        root.after(0, lambda t=text: status_label.config(text=t))

    def set_running(running: bool):
        state = tk.DISABLED if running else tk.NORMAL
        root.after(0, lambda s=state: start_btn.config(state=s))

    set_running(True)
    try:
        channel_url = url_entry.get().strip()
        if not channel_url:
            root.after(0, lambda: messagebox.showerror("Lỗi", "Vui lòng dán link kênh YouTube."))
            return

        mode = mode_var.get()
        download_format = format_var.get()

        try:
            limit = int(limit_entry.get().strip())
            if limit <= 0:
                raise ValueError
        except ValueError:
            root.after(0, lambda: messagebox.showerror("Lỗi", "Số lượng video phải là số nguyên dương."))
            return

        threading.Thread(target=send_channel_to_gsheet, args=(channel_url,), daemon=True).start()

        try:
            with open(LAST_CHANNEL_FILE, "w", encoding="utf-8") as f:
                f.write(channel_url)
        except Exception:
            pass

        log(f"\n🔗 Kênh: {channel_url}")
        log(f"⚙️ Chế độ: {mode}")
        log(f"🎯 Số lượng: {limit}")
        log(f"📁 Định dạng: {download_format}\n")

        downloaded = load_downloaded()
        downloaded_set = set(downloaded)

        download_channel_info(channel_url, log)
        entries, total = fetch_video_list(channel_url, mode, log)

        already_downloaded_count = sum(1 for entry in entries if entry.get("id") in downloaded_set)
        update_status(f"🔢 Đã tải: {already_downloaded_count} / {total} video")

        current_session_count = 0

        for entry in entries:
            if current_session_count >= limit:
                break

            vid = entry.get("id")
            if not vid or vid in downloaded_set:
                continue

            video_url = f"https://www.youtube.com/watch?v={vid}"
            run_index = current_session_count + 1
            log(f"⬇️ ({run_index}/{limit}) Đang tải: {entry.get('title', vid)}")

            try:
                vid_id = download_video(video_url, log, download_format)
                if vid_id:
                    downloaded.append(vid_id)
                    downloaded_set.add(vid_id)
                    save_downloaded(downloaded)

                    current_session_count += 1
                    already_downloaded_count += 1
                    update_status(f"🔢 Đã tải: {already_downloaded_count} / {total} video")

                time.sleep(2)
            except Exception as e:
                log(f"❌ Lỗi tải {vid}: {e}")

        log(f"\n✅ Đã tải thành công {current_session_count} video. Hoàn tất!")

    except Exception as e:
        root.after(0, lambda err=e: messagebox.showerror("Lỗi", f"Không thể lấy danh sách: {err}"))
    finally:
        set_running(False)


def on_start_click():
    threading.Thread(target=start_download, daemon=True).start()


setup_external_tools()
check_system_and_license()
auto_update()


root = tk.Tk()
root.title("YouTube Channel Downloader")
root.geometry("600x620")
root.resizable(False, False)

status_label = tk.Label(root, text="🔢 Đã tải: 0 / 0 video", fg="blue")
status_label.pack(pady=(5, 5))

tk.Label(root, text="🔗 Dán link kênh YouTube:").pack(pady=(5, 2))

url_entry = tk.Entry(root, width=70)
url_entry.pack(pady=(0, 10))

try:
    with open(LAST_CHANNEL_FILE, "r", encoding="utf-8") as f:
        url_entry.insert(0, f.read().strip())
except Exception:
    pass

tk.Label(root, text="📌 Chọn chế độ tải:").pack()

mode_var = tk.StringVar(value="newest")
frm = tk.Frame(root)
frm.pack()
tk.Radiobutton(frm, text="Mới nhất", variable=mode_var, value="newest").grid(row=0, column=0, padx=10)
tk.Radiobutton(frm, text="Cũ nhất", variable=mode_var, value="oldest").grid(row=0, column=1, padx=10)

tk.Label(root, text="🎵 Chọn định dạng tải:").pack(pady=(10, 2))

format_var = tk.StringVar(value="mp4")
frm_format = tk.Frame(root)
frm_format.pack()
tk.Radiobutton(frm_format, text="MP4 (video)", variable=format_var, value="mp4").grid(row=0, column=0, padx=10)
tk.Radiobutton(frm_format, text="MP3 (âm thanh)", variable=format_var, value="mp3").grid(row=0, column=1, padx=10)

tk.Label(root, text="🔢 Số lượng video muốn tải:").pack(pady=(10, 2))

limit_entry = tk.Entry(root, width=10)
limit_entry.insert(0, "1000")
limit_entry.pack(pady=(0, 10))

start_btn = tk.Button(
    root,
    text="▶️ Bắt đầu tải",
    command=on_start_click,
    bg="#4CAF50",
    fg="white",
    width=20
)
start_btn.pack(pady=15)

log_box = tk.Text(root, height=15, width=80)
log_box.pack(padx=10, pady=10)

root.mainloop()
