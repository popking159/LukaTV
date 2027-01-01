from Components.Converter.Poll import Poll
from Components.Converter.Converter import Converter
from enigma import iServiceInformation, iPlayableService  # type: ignore
from Components.Element import cached

# Modernized Codec Mapping for IPTV
codec_data = {
    -1: 'N/A', 0: 'MPEG2', 1: 'AVC/H.264', 2: 'H263', 3: 'VC1', 4: 'MPEG4-VC',
    5: 'VC1-SM', 6: 'MPEG1', 7: 'HEVC/H.265', 8: 'VP8', 9: 'VP9', 10: 'XVID', 21: 'SPARK'
}


class LukaTVServiceInfo(Poll, Converter, object):
    def __init__(self, type):
        Converter.__init__(self, type)
        Poll.__init__(self)
        self.type = type
        self.poll_interval = 1000
        self.poll_enabled = True

    @cached
    def getText(self):
        service = self.source.service
        info = service and service.info()
        if not info:
            return ""

        if self.type == "MediaInfo":
            width = info.getInfo(iServiceInformation.sVideoWidth)
            height = info.getInfo(iServiceInformation.sVideoHeight)

            # Hide the info text entirely until the video stream actually begins decoding
            if width == -1 or height == -1 or width == 0:
                return ""

            progressive = "p" if info.getInfo(
                iServiceInformation.sProgressive) == 1 else "i"
            resolution = f"{width}x{height}{progressive}"

            fps_raw = info.getInfo(iServiceInformation.sFrameRate)
            fps = f"{round(fps_raw / 1000, 2)} fps" if fps_raw > 0 else ""

            v_codec = codec_data.get(info.getInfo(
                iServiceInformation.sVideoType), "")

            audio = service.audioTracks()
            a_codec = ""
            if audio and audio.getCurrentTrack() > -1:
                track = audio.getTrackInfo(audio.getCurrentTrack())
                a_codec = track.getDescription()
                lang = track.getLanguage()
                if lang and lang.lower() != "und":
                    a_codec += f" ({lang})"

            # Build a clean string dropping any empty values
            parts = [p for p in [resolution, fps, v_codec, a_codec] if p]
            return " | ".join(parts)

        return ""
    text = property(getText)

    def changed(self, what):
        if what[0] == self.CHANGED_SPECIFIC:
            if what[1] in (iPlayableService.evVideoSizeChanged, iPlayableService.evUpdatedInfo):
                Converter.changed(self, what)
        elif what[0] != self.CHANGED_SPECIFIC or what[1] in self.interesting_events:
            Converter.changed(self, what)
        elif what[0] == self.CHANGED_POLL:
            self.downstream_elements.changed(what)
