"""Silent stand-ins for the audio side of relay.py (v0): nothing here touches a sound device."""
import threading
import time


def wait_until(cond, timeout=3.0, step=0.005):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(step)
    return cond()


class FakePlayer:
    """Replaces relay.play_sentences. Each sentence "plays" for sentence_sec, in small steps, filling in
    the progress dict exactly like the real player (bytes queued per sentence, bytes consumed)."""

    BYTES_PER_SEC = 1000

    def __init__(self, relay, sentence_sec=0.25):
        self.relay = relay
        self.sentence_sec = sentence_sec
        self.spoken = []      # every line started
        self.completed = []   # lines that played to the end
        self.stopped_at = {}  # line -> time.time() when it noticed the stop flag
        self.started = threading.Event()
        self.playing = False
        self.block = threading.Event()  # set to let lines proceed; cleared holds a line "in synthesis"
        self.block.set()

    def __call__(self, text, stop_flag, progress=None):
        sents = [s for s, _ in self.relay.split_sentences(text)]
        if not sents:
            return
        self.spoken.append(text)
        per = int(self.sentence_sec * self.BYTES_PER_SEC)
        if progress is not None:
            progress["sents"] = sents
            progress["ends"] = [per * (i + 1) for i in range(len(sents))]
            progress["consumed"] = 0
        self.playing = True
        self.started.set()
        cb = progress.get("on_audio") if progress is not None else None
        if cb:
            cb()  # like the real player: the first audio leaves the device now
        try:
            steps = max(1, int(self.sentence_sec / 0.005))
            for _ in sents:
                for _ in range(steps):
                    if stop_flag.is_set():
                        self.stopped_at[text] = time.time()
                        return
                    time.sleep(0.005)
                    if progress is not None:
                        progress["consumed"] += per // steps
            self.completed.append(text)
        finally:
            self.playing = False
