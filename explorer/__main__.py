"""Serve the current local graph, or write a frozen standalone map with no audio."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
import webbrowser
from zoneinfo import ZoneInfo,ZoneInfoNotFoundError

from memory.word_evidence import read_frame
from portable.atlas_html import read_manifest
from portable.review_server import Audio,Handler,Loopback,media_key
from .data import pack,page,snapshot


class Feed:
    def __init__(self,path,zone,media):
        self.path = Path(path).resolve(strict=True)
        self.zone = zone
        self.media = media
        self.lock = threading.RLock()
        self.page,self.policy = page()
        self.db = None
        self.version = None
        self.etag = None
        self.refresh()

    def refresh(self):
        with self.lock:
            stat = self.path.stat()
            physical = (stat.st_dev,stat.st_ino)
            if self.db is None or self.physical!=physical:
                if self.db:
                    self.db.close()
                self.db = sqlite3.connect(self.path.as_uri()+'?mode=ro',uri=True,check_same_thread=False,
                                         isolation_level=None,timeout=3)
                self.db.execute('PRAGMA query_only=ON')
                self.physical,self.version = physical,None
            # data_version values can be compared only on this same long-lived connection.
            stamp = self.db.execute("PRAGMA data_version").fetchone()[0]
            if stamp != self.version:
                with read_frame(self.db):
                    obj,clips = pack(self.db,self.media,zone=self.zone)
                data = json.dumps(obj,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode('utf8')
                self.etag = hashlib.sha256(data).hexdigest()
                self.blob,self.clips,self.version = data,clips,stamp
            return self.etag,self.blob

    def select(self,obj):
        if not isinstance(obj,dict) or set(obj)!={'uid','revision','tag'} or type(obj['revision']) is not int:
            raise ValueError()
        with self.lock:
            tag,_ = self.refresh()
            if tag!=obj['tag'] or not isinstance(obj['uid'],str):
                raise ValueError()
            rev,clip = self.clips[obj['uid']]
            if rev!=obj['revision']:
                raise ValueError()
            return clip

    def close(self):
        with self.lock:
            if self.db:
                self.db.close()
                self.db = None


class View(Handler):
    def do_GET(self):
        app = self.server.review
        if self.allowed(False):
            self.server.seen=time.monotonic()
            return self.reply(200,'text/html; charset=utf-8',[app.page])
        if not self.allowed(False,'graph') or self.headers.get_all('X-Atlas-Map')!=['1']:
            return self.reply(404)
        self.server.seen=time.monotonic()
        try:
            tag,data=app.refresh()
            if self.headers.get_all('If-None-Match')==['"'+tag+'"']:
                return self.reply(204)
            return self.reply(200,'application/json; charset=utf-8',
                              [b'{"tag":"',tag.encode(),b'","data":',data,b'}'])
        except (ValueError,TypeError,OSError,KeyError,sqlite3.Error):
            return self.reply(503)

    def do_POST(self):
        if not self.server.audio or not self.allowed(True) or self.headers.get_all('Content-Type')!=['application/json']:
            return self.reply(404)
        try:
            size,=self.headers.get_all('Content-Length',[])
            if not size.isdecimal() or not 0<int(size)<=384:
                raise ValueError()
            buf=self.rfile.read(int(size))
            if len(buf)!=int(size):
                raise ValueError()
            clip=self.server.review.select(json.loads(buf))
            wav=self.server.audio.render(*clip)
        except (ValueError,TypeError,KeyError,RecursionError,OSError,sqlite3.Error,subprocess.SubprocessError):
            return self.reply(404)
        self.reply(200,'audio/wav',[wav])


def serve(args):
    media={media_key(p):p for p in read_manifest(args.parts)}
    feed=Feed(args.graph,args.zone,media)
    bind=None
    try:
        with Loopback(('127.0.0.1',0),View) as srv:
            srv.review,srv.audio=feed,None
            if media and args.folder:
                ffmpeg=shutil.which('ffmpeg')
                if ffmpeg:
                    bind=os.open(args.folder,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
                    srv.audio=Audio(bind,ffmpeg)
                else:
                    raise ValueError("FFmpeg unavailable")
            srv.host='127.0.0.1:'+str(srv.server_address[1])
            srv.capability='/'+secrets.token_urlsafe(32)+'/'
            url='http://'+srv.host+srv.capability
            srv.timeout=1
            srv.seen=time.monotonic()
            print(url,flush=True)
            if args.open:
                threading.Thread(target=webbrowser.open,args=(url,),daemon=True).start()
            while not args.idle or time.monotonic()-srv.seen<args.idle:
                srv.handle_request()
    finally:
        feed.close()
        if bind is not None:
            os.close(bind)


def main():
    os.umask(0o077)
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('graph',type=Path)
    p.add_argument('--zone',required=True)
    p.add_argument('--export',type=Path)
    p.add_argument('--parts',type=Path)
    p.add_argument('--folder',type=Path)
    p.add_argument('--open',action='store_true')
    p.add_argument('--idle',type=int,default=7200,help='Stop after this many inactive seconds, 0 to disable')
    args=p.parse_args()
    try:
        ZoneInfo(args.zone)
        if (args.parts is None)!=(args.folder is None) or args.idle<0:
            raise ValueError()
        if args.export:
            if args.export.suffix.lower()!='.html' or args.parts or args.open:
                raise ValueError()
            obj=snapshot(args.graph,args.zone)
            data,_=page(obj)
            with args.export.open('xb') as stream:
                stream.write(data)
            print('Saved a private, offline snapshot of',len(obj['sources']),'excerpts.')
        else:
            serve(args)
    except KeyboardInterrupt:
        return 0
    except (KeyError,ValueError,TypeError,sqlite3.Error,OSError,ZoneInfoNotFoundError):
        print('Check the graph, time zone, media manifest, FFmpeg and output file permissions.',file=sys.stderr)
        return 1
    return 0


if __name__=='__main__':
    raise SystemExit(main())
