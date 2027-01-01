import os
import threading
import urllib.request
from twisted.internet import reactor  # type: ignore
from .storage import storage, get_clean_name


def init_cache_directory():
    for folder in (storage.poster_folder, storage.backdrop_folder, storage.imovie_folder, storage.logo_folder):
        try:
            os.makedirs(folder, exist_ok=True)
        except OSError:
            pass


def is_valid_image(path):
    try:
        return bool(path and os.path.exists(path) and os.path.getsize(path) > 100)
    except Exception:
        return False


def get_image_path(url, name, image_type="poster"):
    if not url:
        return ""

    clean_name = get_clean_name(name)

    # Route to Aglare-compatible global folders
    if image_type == "poster":
        folder = storage.poster_folder
        filename = f"{clean_name}.jpg"
    elif image_type == "backdrop":
        folder = storage.backdrop_folder
        filename = f"{clean_name}.jpg"
    elif image_type == "logo":
        folder = storage.logo_folder
        filename = f"{clean_name}.png"
    else:
        folder = "/tmp"
        filename = f"{clean_name}.jpg"

    return os.path.join(folder, filename)


def download_image(url, name, callback, image_type="poster", local_path=None):
    if not local_path:
        local_path = get_image_path(url, name, image_type)

    if os.path.exists(local_path):
        if is_valid_image(local_path):
            if callback:
                callback(local_path)
            return
        else:
            try:
                os.remove(local_path)
            except Exception:
                pass

    def _download_thread():
        temp_path = f"{local_path}.tmp.{os.getpid()}_{threading.get_ident()}"
        try:
            from .user_agents import get_global_user_agent
            req = urllib.request.Request(
                url, headers={"User-Agent": get_global_user_agent()})
            with urllib.request.urlopen(req, timeout=5) as response:
                data = response.read()

            if len(data) > 100:
                with open(temp_path, 'wb') as out_file:
                    out_file.write(data)
                os.replace(temp_path, local_path)
                if callback:
                    reactor.callFromThread(callback, local_path)
            else:
                if os.path.exists(temp_path):
                    try:
                        os.remove(temp_path)
                    except Exception:
                        pass
        except Exception:
            if os.path.exists(temp_path):
                try:
                    os.remove(temp_path)
                except Exception:
                    pass

    threading.Thread(target=_download_thread).start()
