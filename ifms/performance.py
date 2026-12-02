"""Bounded, process-local cache of public immutable-release search responses.

No client data or cookies are used. Atomic replacement changes the file identity;
mtime and size additionally cover local edits. Never cache a response if the
snapshot changed while it was being read. Cache eviction is LRU and byte-bounded.
"""
from collections import OrderedDict
from threading import RLock
from pathlib import Path


def generation(path):
    path=Path(path)
    try:
        s=path.stat()
        # WAL changes are not expected for published snapshots; account for them
        # nevertheless if an operator modifies a copy in place.
        try:
            w=Path(str(path)+'-wal').stat(); wal=(w.st_size,w.st_mtime_ns,w.st_ctime_ns)
        except FileNotFoundError: wal=None
        return (str(path.resolve()),s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns,wal)
    except OSError:
        return None


class ReleaseCache:
    def __init__(self, max_entries=128, max_bytes=12*1024*1024):
        self.max_entries=max_entries;self.max_bytes=max_bytes
        self.lock=RLock();self.entries=OrderedDict();self.bytes=0

    def get(self,key):
        with self.lock:
            value=self.entries.get(key)
            if value is not None:self.entries.move_to_end(key)
            return value

    def put(self,key,value):
        if len(value)>self.max_bytes or self.max_entries<1:return
        with self.lock:
            previous=self.entries.pop(key,None)
            if previous is not None:self.bytes-=len(previous)
            self.entries[key]=value;self.bytes+=len(value)
            while len(self.entries)>self.max_entries or self.bytes>self.max_bytes:
                _,old=self.entries.popitem(last=False);self.bytes-=len(old)

    def clear(self):
        with self.lock:self.entries.clear();self.bytes=0
