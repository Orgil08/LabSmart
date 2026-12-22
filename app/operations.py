"""SQLite snapshots and optional Redis sessions for LabSmart."""
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import time
from contextlib import closing


def snapshot(source, dest):
    """Use SQLite's live backup API. Never overwrite an existing file."""
    source, dest = Path(source).resolve(strict=True), Path(dest)
    with closing(sqlite3.connect(source.as_uri()+'?mode=ro',uri=True)) as src:
        if src.execute("SELECT count(*) FROM sqlite_master WHERE name IN ('users','equipment','loans')").fetchone()[0]!=3:
            raise ValueError('Not a LabSmart database')
        fd=os.open(dest,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
        os.close(fd)
        try:
            with closing(sqlite3.connect(dest)) as dst:
                src.backup(dst)
                if dst.execute('PRAGMA integrity_check').fetchone()[0]!='ok':
                    raise ValueError('SQLite integrity check failed')
        except Exception:
            dest.unlink(missing_ok=True)
            raise


class Sessions:
    def __init__(self, url=None):
        self.local={}
        self.cache=None
        if url:
            import redis
            self.cache=redis.Redis.from_url(url, socket_timeout=3, socket_connect_timeout=3)
            self.cache.ping()

    @staticmethod
    def key(token):
        return 'labsmart:session:'+hashlib.sha256(token.encode()).hexdigest()

    def __setitem__(self,token,item):
        record={k:item[k] for k in ('id','csrf','expires')}
        if self.cache is None:
            self.local[token]=record
            return
        key=self.key(token)
        ttl=max(1,int(record['expires']-time.time()))
        index='labsmart:user:'+str(record['id'])
        with self.cache.pipeline() as pipe:
            pipe.setex(key,ttl,json.dumps(record))
            pipe.sadd(index,key)
            pipe.expire(index,ttl+5)
            pipe.execute()

    def get(self,token):
        if not token:
            return None
        if self.cache is None:
            return self.local[token].copy() if token in self.local else None
        data=self.cache.get(self.key(token))
        return json.loads(data) if data else None

    def pop(self,token,default=None):
        if self.cache is None:
            return self.local.pop(token,default)
        self.cache.delete(self.key(token))

    def prune(self,now):
        for token in [t for t,item in self.local.items() if item['expires']<now]:
            del self.local[token]

    def revoke(self,uid):
        if self.cache is None:
            for token in [t for t,item in self.local.items() if item['id']==uid]:
                del self.local[token]
            return
        index='labsmart:user:'+str(uid)
        self.cache.delete(index,*self.cache.smembers(index))


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description='Copy or restore to a NEW LabSmart database path')
    parser.add_argument('source')
    parser.add_argument('destination')
    args=parser.parse_args()
    snapshot(args.source,args.destination)
    print('Integrity check passed')
