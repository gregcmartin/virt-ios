"""Compact changes to the visible accessibility tree, scoped to a single MCP session."""
import hashlib
import json


def secure(row):
    return bool(row.get('secure') or 'secure' in str(row.get('role','')).lower())


def controls(rows):
    result=[]
    for i,row in enumerate(rows):
        if not row.get('visible',True):
            continue
        if secure(row):
            result.append(dict(index=i,secure=True))
            continue
        item={k:row[k] for k in ('role','label','value','identifier','enabled','selected','clickable')
              if row.get(k) is not None and row[k]!=''}
        if any(k in item for k in ('label','value','identifier')):
            result.append(dict(index=i,**item))
    return result


def encode(obj):
    return json.dumps(obj,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()


def fingerprint(view):
    return hashlib.sha256(encode([view['app'],view['pid'],controls(view['elements'])])).hexdigest()


class Tracker:
    """Keep one observation in memory. Invalid bases always return a complete observation."""
    def __init__(self):
        self.last=None

    def update(self,view,since):
        app,pid=view['app'],view['pid']
        token=fingerprint(view)
        rows={e['index']:e for e in controls(view['elements'])}
        full=not self.last or self.last[:3]!=(app,pid,since)
        old={} if full else self.last[3]
        self.last=(app,pid,token,rows)
        return dict(app=app,pid=pid,state_id=token,full=full,count=len(rows),
                    changed=[e for i,e in rows.items() if e!=old.get(i)],
                    removed=sorted(old.keys()-rows.keys()))
