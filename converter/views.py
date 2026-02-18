import os
import uuid
import ffmpeg
import re
import glob
import time
from threading import Thread
from django.shortcuts import render
from django.conf import settings
from django.http import JsonResponse, FileResponse, HttpResponseNotFound
from yt_dlp import YoutubeDL
from yt_dlp.utils import DownloadError
from django.views.decorators.csrf import csrf_exempt
import urllib.parse

conversion_status = {}

# Eski dosyaları temizle (1 saatten eski)
def cleanup_old_files():
    try:
        media_dir = settings.MEDIA_ROOT
        now = time.time()
        one_hour_ago = now - 3600  # 1 saat
        
        for filepath in glob.glob(os.path.join(media_dir, '*')):
            if os.path.isfile(filepath):
                file_mtime = os.path.getmtime(filepath)
                if file_mtime < one_hour_ago:
                    os.remove(filepath)
    except Exception:
        pass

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
    if not url.startswith("https") or not ("youtube.com" in url or "youtu.be" in url):
        return JsonResponse({"success": False, "error": "Geçerli bir YouTube bağlantısı girin."})

    task_id = str(uuid.uuid4())
    conversion_status[task_id] = {"progress": 0, "stage": "Hazırlanıyor..."}

    def background_task():
        try:
            # Eski dosyaları temizle
            cleanup_old_files()
            
            download_dir = settings.MEDIA_ROOT
            output_mp3 = os.path.join(download_dir, f"{task_id}.mp3")

            ydl_opts = {
                'format': 'bestaudio/best',
                'outtmpl': os.path.join(download_dir, f'{task_id}.%(ext)s'),
                'progress_hooks': [make_progress_hook(task_id)],
                'quiet': True,
                'noplaylist': True,  # Her zaman tek video indir
                'skip_download': False,
                # Bot korumasını bypass etmek için
                'extractor_args': {'youtube': {'player_client': ['android', 'web']}},
                'http_headers': {
                    'User-Agent': 'Mozilla/5.0 (Linux; Android 12; SM-S906N Build/QP1A.190711.020) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.6099.43 Mobile Safari/537.36',
                    'Accept-Language': 'en-US,en;q=0.9',
                },
                'socket_timeout': 30,
                'retries': 3,
            }

            conversion_status[task_id] = {"progress": 1, "stage": "İndiriliyor..."}

            with YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(url, download=True)
                downloaded_path = ydl.prepare_filename(info)

            conversion_status[task_id] = {"progress": 80, "stage": "Dönüştürülüyor..."}

            ffmpeg.input(downloaded_path).output(output_mp3).overwrite_output().run(quiet=True)

            # Geçici indirilen dosyayı sil
            if os.path.exists(downloaded_path):
                os.remove(downloaded_path)
            
            # task_id ile başlayan diğer geçici dosyaları temizle (webm, m4a vs)
            for temp_file in glob.glob(os.path.join(download_dir, f'{task_id}.*')):
                if not temp_file.endswith('.mp3'):
                    try:
                        os.remove(temp_file)
                    except:
                        pass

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

    # Bot bypass ayarları
    ydl_base_opts = {
        'quiet': True,
        'extractor_args': {'youtube': {'player_client': ['android', 'web']}},
        'http_headers': {
            'User-Agent': 'Mozilla/5.0 (Linux; Android 12; SM-S906N Build/QP1A.190711.020) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.6099.43 Mobile Safari/537.36',
            'Accept-Language': 'en-US,en;q=0.9',
        },
    }

    # eğer playlist_url ye ulaşılamıyorsak 200 dışı hata kodu dönerse hata mesajı bastır
    try:
        with YoutubeDL({**ydl_base_opts, 'extract_flat': True, 'skip_download': True}) as ydl:
            ydl.extract_info(playlist_url, download=False)
    except Exception as e:
        return JsonResponse({"success": False, "error": "Playlist bağlantısı geçersiz."})

    try:
        with YoutubeDL({**ydl_base_opts, 'extract_flat': 'in_playlist', 'skip_download': True}) as ydl:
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

    # Dosyayı belleğe oku
    from django.http import HttpResponse
    from io import BytesIO
    
    with open(file_path, 'rb') as f:
        file_data = BytesIO(f.read())
    
    # Dosyayı sil
    try:
        os.remove(file_path)
    except:
        pass
    
    # Status'u temizle
    if file_id in conversion_status:
        del conversion_status[file_id]
    
    response = HttpResponse(file_data.getvalue(), content_type='audio/mpeg')
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    return response
