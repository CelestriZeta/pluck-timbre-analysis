"""Collect byte-identical CTIS WAV members via HTTP ranges (stdlib only)."""
import argparse
import ast
import concurrent.futures
import hashlib
import io
import json
from pathlib import Path
import struct
import time
import urllib.request
import wave
import zipfile
import zlib

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'data' / 'ctis_plucked'
SOURCE = OUT / 'sources'
BASE = 'https://modelscope.cn/datasets/ccmusic-database/CTIS/resolve/'
REV = 'd79a3553ebea9945040f99bfa3db69e1014827eb'
URL = BASE + REV + '/data/audio.zip'
SIZE = 6468132216

def get(url, start=None, end=None):
    for attempt in range(5):
        try:
            headers = {} if start is None else {'Range': f'bytes={start}-{end}'}
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=90) as r:
                if start is not None:
                    expected = f'bytes {start}-{end}/'
                    if r.status != 206 or not r.headers.get('Content-Range', '').startswith(expected):
                        raise RuntimeError('Server did not honor range: ' + str(r.headers))
                data = r.read()
                if start is not None and len(data) != end-start+1:
                    raise RuntimeError('Truncated range')
                return data
        except Exception:
            if attempt == 4:
                raise
            time.sleep(1+attempt)

def save(name, obj):
    p = OUT / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding='utf-8')

class Remote(io.RawIOBase):
    def __init__(self): self.pos = 0
    def seekable(self): return True
    def seek(self, offset, whence=0):
        self.pos = offset if whence == 0 else self.pos+offset if whence == 1 else SIZE+offset
        return self.pos
    def tell(self): return self.pos
    def read(self, n=-1):
        n = min(SIZE-self.pos, n if n >= 0 else SIZE)
        if n <= 0: return b''
        data = get(URL, self.pos, self.pos+n-1)
        self.pos += len(data)
        return data

def prepare():
    SOURCE.mkdir(parents=True, exist_ok=True)
    for name in ['CTIS.py', 'README.md', 'data/data.py']:
        (SOURCE / name.replace('/', '_')).write_bytes(get(BASE+REV+'/'+name))
    hf = get('https://huggingface.co/api/datasets/ccmusic-database/CTIS')
    (SOURCE/'huggingface_dataset.json').write_bytes(hf)
    tree = ast.parse((SOURCE/'CTIS.py').read_text(encoding='utf-8'))
    names = next(ast.literal_eval(n.value) for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='_NAMES' for t in n.targets))
    save('labels.json', names)
    with zipfile.ZipFile(Remote()) as z:
        rows = [{'member': i.filename, 'bytes': i.file_size, 'compressed_bytes': i.compress_size,
                 'offset': i.header_offset, 'crc32': i.CRC, 'method': i.compress_type}
                for i in z.infolist() if not i.is_dir()]
    save('archive_inventory.json', rows)
    print(json.dumps({k: v for k,v in names.items() if k.startswith('T') or k in ['L0313','L0314']},ensure_ascii=True))
    print('Members',len(rows),'bytes',sum(r['bytes'] for r in rows),flush=True)

def download_one(row):
    member = row['member']
    code = member.split('/')[-2]
    dest = OUT / 'audio' / code / member.split('/')[-1]
    if dest.exists() and dest.stat().st_size == row['bytes'] and zlib.crc32(dest.read_bytes()) == row['crc32']:
        return member
    # Local header + filename + optional ZIP64 extra fields + compressed payload.
    header = get(URL,row['offset'],row['offset']+29)
    if header[:4] != b'PK\x03\x04': raise RuntimeError('Invalid local ZIP header')
    nl,el = struct.unpack_from('<HH',header,26)
    start = row['offset']+30+nl+el
    compressed = get(URL,start,start+row['compressed_bytes']-1)
    data = zlib.decompress(compressed,-15) if row['method']==8 else compressed if row['method']==0 else None
    if data is None or len(data)!=row['bytes'] or zlib.crc32(data)!=row['crc32']:
        raise RuntimeError('ZIP integrity check failed: '+member)
    dest.parent.mkdir(parents=True,exist_ok=True)
    tmp = dest.with_suffix('.wav.part')
    tmp.write_bytes(data)
    tmp.replace(dest)
    return member

def download():
    selection = json.loads((OUT/'selection.json').read_text(encoding='utf-8'))
    inventory = json.loads((OUT/'archive_inventory.json').read_text(encoding='utf-8'))
    rows = [r for r in inventory if r['member'].split('/')[-2] in selection['download_codes'] and r['member'].lower().endswith('.wav')]
    print('Selected',len(rows),'files;',round(sum(r['bytes'] for r in rows)/1e9,3),'GB',flush=True)
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        jobs = {pool.submit(download_one,r):r for r in rows}
        for n,f in enumerate(concurrent.futures.as_completed(jobs),1):
            f.result()
            if n%20==0 or n==len(rows): print('Downloaded/verified',n,'/',len(rows),flush=True)

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('action',choices=['prepare','download'])
    args=parser.parse_args()
    prepare() if args.action=='prepare' else download()
