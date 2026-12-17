"""Record only verified label transitions. Keep private screen content out of recordings."""
import hmac
import json
import os
import secrets
import time

import policy
from profiles import state
from snapshots import name
from semantic import controls, encode, fingerprint, secure

MAX_STEPS=32


def directory():
    policy.require(os.getenv('VIRT_IOS_WORKFLOWS')=='1','Local recording and replay are disabled.')
    root=state()/'workflows'
    policy.require(not root.is_symlink(),'Unexpected workflow directory.')
    root.mkdir(mode=0o700,parents=True,exist_ok=True)
    return root


def signing_key(root):
    path=root/'key'
    if not path.exists():
        with path.open('xb') as f:
            f.write(secrets.token_bytes(32))
    policy.require(not path.is_symlink() and path.stat().st_size==32,'Invalid workflow key.')
    return path.read_bytes()


def tag(key,value):
    return hmac.digest(key,encode(value),'sha256').hex()


def screen(key,view):
    rows=view['elements']
    policy.require(rows and not any(secure(e) for e in rows),'Private or empty screen. Recording refused.')
    policy.navigation_text(policy.text_of(rows)+[str(e.get('label','')) for e in rows])
    return tag(key,[view['app'],controls(rows)])


def load(workflow):
    root=directory()
    path=root/(name(workflow)+'.json')
    policy.require(path.is_file() and not path.is_symlink() and path.stat().st_size<=16384,
                   'Missing or invalid recording.')
    record=json.loads(path.read_text())
    key=signing_key(root)
    data=record['data']
    policy.require(hmac.compare_digest(record['mac'],tag(key,[workflow,data])) and
                   data['version']==1 and 0<len(data['steps'])<=MAX_STEPS,'Untrusted workflow.')
    return data,key


def wait_changed(app,pid,key,prior,expected=None):
    deadline=time.monotonic()+60
    previous=None
    while time.monotonic()<deadline:
        time.sleep(.25)
        view=policy.snapshot(app)
        policy.require(view['pid']==pid,'App restarted. Verify the outcome manually.')
        current=screen(key,view)
        if current!=prior and current==previous and (expected is None or current==expected):
            return current
        previous=current
    raise ValueError('No stable expected transition. Inspect manually. Do not repeat the tap.')


class Recorder:
    def __init__(self):
        self.recording=None

    def begin(self,workflow,app):
        policy.ready()
        root=directory()
        path=root/(name(workflow)+'.json')
        policy.require(not path.exists() and self.recording is None,'Recording active or name already used.')
        view=policy.snapshot(app)
        key=signing_key(root)
        self.recording=(workflow,app,view['pid'],key,screen(key,view),[])
        return dict(recording=workflow,app=app,max_steps=MAX_STEPS)

    def finish(self,save):
        policy.require(self.recording is not None,'No active recording.')
        workflow,app,pid,key,_,steps=self.recording
        self.recording=None
        if save:
            policy.ready()
            policy.require(steps,'No verified transitions.')
            data=dict(version=1,app=app,steps=steps)
            record=dict(data=data,mac=tag(key,[workflow,data]))
            with (directory()/(workflow+'.json')).open('xb') as f:
                f.write(encode(record))
        return dict(workflow=workflow,steps=len(steps),saved=save)

    def tap(self,view,label,clickable,send):
        if self.recording is None:
            return send()
        workflow,app,pid,key,prior,steps=self.recording
        self.recording=None  # Abandon partial demonstrations on any uncertain result.
        policy.require(view['app']==app and view['pid']==pid and len(steps)<MAX_STEPS and
                       screen(key,view)==prior,'Recording interrupted. Start again from a known state.')
        result=send()
        policy.require(result.get('tapped') is True,'Unconfirmed input. Do not repeat.')
        after=wait_changed(app,pid,key,prior)
        steps.append(dict(before=prior,after=after,selector=tag(key,label.casefold()),clickable=clickable))
        self.recording=(workflow,app,pid,key,after,steps)
        return result


def replay(workflow,step,view,state_id,send):
    data,key=load(workflow)
    policy.require(0<=step<len(data['steps']) and view['app']==data['app'] and
                   fingerprint(view)==state_id,'Wrong app, step or stale observation.')
    action=data['steps'][step]
    policy.require(screen(key,view)==action['before'],'Workflow screen changed. No input sent.')
    labels={r['label'] for r in view['elements'] if isinstance(r.get('label'),str)
            and tag(key,r['label'].casefold())==action['selector']}
    policy.require(len(labels)==1,'No unique matching workflow selector.')
    label=labels.pop()
    policy.unique(view['elements'],label,action['clickable'])
    policy.require(policy.active()==(view['app'],view['pid']),'Foreground changed.')
    result=send(label,action['clickable'])
    policy.require(result.get('tapped') is True,'Input uncertain. Do not retry.')
    wait_changed(view['app'],view['pid'],key,action['before'],action['after'])
    return dict(step=step,verified=True,complete=step+1==len(data['steps']))
