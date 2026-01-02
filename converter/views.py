import os
import uuid
import ffmpeg
import re
from threading import Thread
from django.shortcuts import render
from django.conf import settings
from django.http import JsonResponse, FileResponse, HttpResponseNotFound
from yt_dlp import YoutubeDL
from yt_dlp.utils import DownloadError
from django.views.decorators.csrf import csrf_exempt
import urllib.parse

conversion_status = {}

def home(request):
    return render(request, "home.html")


def make_progress_hook(task_id):
    def hook(d):
        if d.get('status') == 'downloading':
            downloaded = d.get('downloaded_bytes', 0)
            total = d.get('total_bytes') or d.get('total_bytes_estimate') or 1
            percent = int(float(downloaded) / float(total) * 100)
            conversion_status[task_id] = {
                "progress": percent,
                "stage": "İndiriliyor..."
            }
    return hook


@csrf_exempt
def convert_view(request):
    if request.method != 'POST':
        return JsonResponse({"success": False, "error": "POST isteği bekleniyor."})

    url = request.POST.get("url", "").strip()
    if not url.startswith("https") or "youtube.com" not in url:
        return JsonResponse({"success": False, "error": "Geçerli bir YouTube bağlantısı girin."})

    playlist_mode = request.POST.get("playlist") == "on"
    task_id = str(uuid.uuid4())
    conversion_status[task_id] = {"progress": 0, "stage": "Hazırlanıyor..."}

    def background_task():
        try:
            download_dir = settings.MEDIA_ROOT
            output_mp3 = os.path.join(download_dir, f"{task_id}.mp3")

            ydl_opts = {
                'format': 'bestaudio/best',
                'outtmpl': os.path.join(download_dir, f'{task_id}.%(ext)s'),
                'progress_hooks': [make_progress_hook(task_id)],
                'quiet': True,
                'noplaylist': not playlist_mode,
                'playlist_items': '1' if not playlist_mode else None,
                'skip_download': False,
            }

            conversion_status[task_id] = {"progress": 1, "stage": "İndiriliyor..."}

            with YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(url, download=True)
                downloaded_path = ydl.prepare_filename(info)

            conversion_status[task_id] = {"progress": 80, "stage": "Dönüştürülüyor..."}

            ffmpeg.input(downloaded_path).output(output_mp3).overwrite_output().run(quiet=True)

            if os.path.exists(downloaded_path):
                os.remove(downloaded_path)

            raw_title = info.get("title", "converterinitlab_audio")
            safe_title = re.sub(r'[\\/:"*?<>|]+', '', raw_title).strip()
            thumbnail = info.get("thumbnail", "")

            conversion_status[task_id] = {
                "progress": 100,
                "stage": "Hazır!",
                "download_url": f"/download/{task_id}/?title={safe_title}",
                "title": safe_title,
                "thumbnail": thumbnail
            }

        except DownloadError:
            conversion_status[task_id] = {
                "progress": 0,
                "stage": "Hata: Video indirilemedi veya bulunamadı."
            }
        except ffmpeg.Error:
            conversion_status[task_id] = {
                "progress": 0,
                "stage": "Hata: FFmpeg dönüştürme hatası."
            }
        except Exception as e:
            conversion_status[task_id] = {
                "progress": 0,
                "stage": f"Hata: {str(e)}"
            }

    Thread(target=background_task).start()
    return JsonResponse({"success": True, "task_id": task_id})

@csrf_exempt
def playlist_extract(request):
    if request.method != 'POST':
        return JsonResponse({"success": False, "error": "POST isteği bekleniyor."})

    url = request.POST.get("url", "").strip()
    if not url or "list=" not in url:
        return JsonResponse({"success": False, "error": "Geçerli bir playlist bağlantısı girin."})

    parsed = urllib.parse.urlparse(url)
    query = urllib.parse.parse_qs(parsed.query)
    list_id = query.get("list", [None])[0]

    if not list_id:
        return JsonResponse({"success": False, "error": "Playlist ID alınamadı."})

    playlist_url = f"https://www.youtube.com/playlist?list={list_id}"

    # eğer playlist_url ye ulaşılamıyorsak 200 dışı hata kodu dönerse hata mesajı bastır
    try:
        with YoutubeDL({
            'quiet': True,
            'extract_flat': True,
            'skip_download': True,
        }) as ydl:
            ydl.extract_info(playlist_url, download=False)
    except Exception as e:
        return JsonResponse({"success": False, "error": "Playlist bağlantısı geçersiz."})

    try:
        with YoutubeDL({
            'quiet': True,
            'extract_flat': 'in_playlist',
            'skip_download': True,
        }) as ydl:
            info = ydl.extract_info(playlist_url, download=False)

        if "entries" not in info:
            return JsonResponse({"success": False, "error": "Playlist içeriği alınamadı."})

        videos = []
        for video in info['entries']:
            videos.append({
                "id": video.get("id"),
                "title": video.get("title"),
                "url": f"https://www.youtube.com/watch?v={video.get('id')}",
                "thumbnail": f"https://img.youtube.com/vi/{video.get('id')}/hqdefault.jpg"
            })

        return JsonResponse({"success": True, "videos": videos})

    except Exception as e:
        return JsonResponse({"success": False, "error": str(e)})


def get_status(request, task_id):
    status = conversion_status.get(str(task_id))
    if not status:
        return JsonResponse({"progress": 0, "stage": "Hazırlanıyor..."})
    return JsonResponse(status)


def download_file(request, file_id):
    file_path = os.path.join(settings.MEDIA_ROOT, f"{file_id}.mp3")
    if not os.path.exists(file_path):
        return HttpResponseNotFound("Dosya bulunamadı")

    raw_title = request.GET.get("title", "conerverterinitlab_audio")
    safe_title = re.sub(r'[\\/:"*?<>|]+', '', raw_title).strip()
    filename = f"{safe_title}.mp3"

    return FileResponse(open(file_path, 'rb'), as_attachment=True, filename=filename)
