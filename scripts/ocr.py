"""Local Tesseract text from the emulated display. No files or cloud OCR."""
import csv
import hashlib
import io
import shutil
import struct
import subprocess


def layout_id(png, app, pid):
    """Bind an unlabeled tap to the app process and pixels below the status bar."""
    from PIL import Image
    with Image.open(io.BytesIO(png)) as frame:
        w,h=frame.size
        body=frame.crop((0,int(h*.05),w,h))
        digest=hashlib.sha256(f'{app}:{pid}:{w}:{h}:'.encode())
        digest.update(body.convert('RGB').tobytes())
        return digest.hexdigest()


def engine_path():
    return shutil.which('tesseract') or shutil.which('tesseract',path='/opt/homebrew/bin:/usr/local/bin:/usr/bin')


def parse(tsv,width,height):
    groups = {}
    for r in csv.DictReader(io.StringIO(tsv), delimiter='\t', quoting=csv.QUOTE_NONE):
        if r['level']!='5' or not (r.get('text') or '').strip():
            continue
        key=tuple(r[k] for k in ('page_num','block_num','par_num','line_num'))
        x,y,w,h=(int(r[k]) for k in ('left','top','width','height'))
        if not (0<=x<x+w<=width and 0<=y<y+h<=height):
            continue
        groups.setdefault(key,[]).append((r['text'],float(r['conf']),x,y,x+w,y+h))
    lines=[]
    for words in groups.values():
        x=min(w[2] for w in words)
        y=min(w[3] for w in words)
        right=max(w[4] for w in words)
        bottom=max(w[5] for w in words)
        lines.append(dict(text=' '.join(w[0] for w in words),
                          min_word_confidence=round(min(w[1] for w in words)/100,3),
                          bounds=dict(x=x/width,y=y/height,width=(right-x)/width,height=(bottom-y)/height)))
    return dict(width=width,height=height,lines=lines)


def recognize(png):
    engine = engine_path()
    if not engine:
        raise RuntimeError('Install Tesseract and English data for local OCR')
    if not png.startswith(b'\x89PNG\r\n\x1a\n') or len(png)<24:
        raise ValueError('Missing guest image')
    size=struct.unpack_from('>II',png,16)
    proc = subprocess.run([engine,'stdin','stdout','-l','eng','--psm','11','tsv'],input=png,
                          capture_output=True,timeout=40)
    if proc.returncode:
        raise RuntimeError('Local OCR failed. Check Tesseract English data.')
    return parse(proc.stdout.decode('utf-8'),*size)
