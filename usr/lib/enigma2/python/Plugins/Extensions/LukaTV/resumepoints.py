import os
import pickle as cPickle
from time import time

CACHE_DIR = "/etc/enigma2/lukatv"
RESUME_FILE = os.path.join(CACHE_DIR, "resumepoints.pkl")


def loadResumePoints():
    try:
        if os.path.exists(RESUME_FILE):
            with open(RESUME_FILE, "rb") as f:
                return cPickle.load(f)
    except Exception:
        pass
    return {}


resumePointCache = loadResumePoints()


def saveResumePoints():
    try:
        if not os.path.exists(CACHE_DIR):
            os.makedirs(CACHE_DIR, exist_ok=True)
        with open(RESUME_FILE, "wb") as f:
            cPickle.dump(resumePointCache, f, cPickle.HIGHEST_PROTOCOL)
    except Exception:
        pass


def clearOldResumePoints(max_age_days=14):
    now = int(time())
    max_age = int(max_age_days) * 24 * 60 * 60
    for key in list(resumePointCache.keys()):
        try:
            entry = resumePointCache[key]
            lru = int(entry[0])
            if now - lru > max_age:
                del resumePointCache[key]
        except Exception:
            try:
                del resumePointCache[key]
            except KeyError:
                pass


def setResumePoint(session):
    service = session.nav.getCurrentService()
    ref = session.nav.getCurrentlyPlayingServiceReference()
    if not service or not ref or "http" not in ref.toString():
        return

    seek = service.seek()
    if not seek:
        return
    pos = seek.getPlayPosition()
    if pos[0]:
        return

    ref_string = ref.toString()
    lru = int(time())
    length = seek.getLength()
    length_val = length[1] if length else None

    # Only save if watched more than 30 seconds and less than 95% of the video
    if pos[1] > 2700000 and (not length_val or pos[1] < length_val * 0.95):
        resume_data = [lru, pos[1], length_val]
        resumePointCache[ref_string] = resume_data

        parts = ref_string.split(":", 1)
        if len(parts) == 2:
            ref_body = parts[1]
            for streamtype in ("4097", "5001", "5002", "8193"):
                key = str(streamtype) + ":" + ref_body
                resumePointCache[key] = resume_data
    else:
        delResumePoint(ref)

    clearOldResumePoints(14)
    saveResumePoints()


def delResumePoint(ref):
    try:
        del resumePointCache[ref.toString()]
    except KeyError:
        pass
    saveResumePoints()


def getResumePoint(session, ref=None):
    if not ref:
        if session.nav.getCurrentlyPlayingServiceReference() and "http" in session.nav.getCurrentlyPlayingServiceReference().toString():
            ref = session.nav.getCurrentlyPlayingServiceReference()

    if ref and ref.type != 1:
        try:
            entry = resumePointCache[ref.toString()]
            entry[0] = int(time())
            return entry[1]
        except KeyError:
            pass
    return None
