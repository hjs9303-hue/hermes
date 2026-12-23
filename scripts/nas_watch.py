# -*- coding: utf-8 -*-
"""nas_watch.py — NAS(SMB/CIFS) 큐 폴더의 변경을 inotify 로 기다린다 (261217-CPU01).

5초마다 폴더를 통째로 다시 읽던 감시자를 '변경 이벤트가 올 때까지 자고, 최대 timeout 초에 한 번은 깨서 확인'으로 바꾼다.
CIFS 여도 inotify_add_watch 가 동작하는 것을 실측했다(2026-12-17).

사용:
    from nas_watch import watch_dirs, wait_change
    w = watch_dirs([DIR1, DIR2])
    woke = wait_change(w, timeout=60)   # True=변경 있음, False=시간 만료
"""
import ctypes, os, select, time

IN_MODIFY = 0x2
IN_CLOSE_WRITE = 0x8
IN_MOVED_TO = 0x80
IN_MOVED_FROM = 0x40
IN_CREATE = 0x100
IN_DELETE = 0x200
IN_ATTRIB = 0x4
_MASK = IN_CREATE | IN_DELETE | IN_MODIFY | IN_CLOSE_WRITE | IN_MOVED_TO | IN_MOVED_FROM

_libc = ctypes.CDLL("libc.so.6", use_errno=True)


class Watch:
    def __init__(self, dirs, recursive=False):
        self.dirs = [str(d) for d in dirs]
        self.recursive = recursive
        self.fd = _libc.inotify_init1(0)
        self.wd = {}
        if self.fd < 0:
            raise OSError("inotify_init1 failed")
        self.add_dirs(self.dirs)

    def add(self, path):
        try:
            w = _libc.inotify_add_watch(self.fd, path.encode(), _MASK)
            if w >= 0:
                self.wd[w] = path
            return w
        except Exception:
            return -1

    def add_dirs(self, dirs):
        for d in dirs:
            if os.path.isdir(d):
                self.add(d)
                if self.recursive:
                    try:
                        for name in os.listdir(d):
                            sub = os.path.join(d, name)
                            if os.path.isdir(sub):
                                self.add(sub)
                    except Exception:
                        pass

    def close(self):
        try:
            os.close(self.fd)
        except Exception:
            pass


def watch_dirs(dirs, recursive=False):
    try:
        return Watch(dirs, recursive=recursive)
    except Exception:
        return None


def wait_change(w, timeout=60.0, settle=0.6):
    """변경을 timeout 초까지 기다린다. 이벤트를 읽어 버리고 True. 시간 만료면 False.

    settle: 하나가 오면 이 초 동안 더 모아서(파일 쓰기가 여러 이벤트를 낸다) 한꺼번에 돌려준다.
    """
    if w is None:
        time.sleep(timeout)
        return False
    end = time.time() + max(0.1, timeout)
    got = False
    while True:
        left = end - time.time()
        if left <= 0:
            return got
        try:
            r, _, _ = select.select([w.fd], [], [], min(left, 1.0))
        except Exception:
            time.sleep(min(left, 1.0))
            continue
        if not r:
            continue
        try:
            buf = os.read(w.fd, 65536)
        except Exception:
            return got
        if not buf:
            continue
        got = True
        # settle: 연달아 오는 이벤트를 이만큼 모은 뒤 한 번에 돌려준다.
        _st_end = time.time() + max(0.0, settle)
        while time.time() < _st_end:
            try:
                r2, _, _ = select.select([w.fd], [], [], max(0.0, _st_end - time.time()))
            except Exception:
                break
            if not r2:
                break
            try:
                if not os.read(w.fd, 65536):
                    break
            except Exception:
                break
        # 새 하위폴더가 생겼으면 감시 추가(진행중/<who>/)
        try:
            i = 0
            while i + 16 <= len(buf):
                wd = int.from_bytes(buf[i:i + 4], "little", signed=True)
                ln = int.from_bytes(buf[i + 12:i + 16], "little")
                name = buf[i + 16:i + 16 + ln].split(b"\x00")[0].decode("utf-8", "replace")
                i += 16 + ln
                if wd in w.wd and w.recursive and name:
                    p = os.path.join(w.wd[wd], name)
                    if os.path.isdir(p):
                        w.add(p)
        except Exception:
            pass
        return True
