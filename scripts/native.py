"""Account-free launch checks. A matching native foreground cannot prove a valid account."""
import hmac
import os
import secrets
import time

from guest_clock import sample
from ipa import check, safe_id
from ocr import engine_path, recognize
from phone import display, guest, read_group, rpc, store_status
from profiles import state


def classify(lines):
    text=' '.join(' '.join(lines).casefold().split())
    if ('sign in to app store' in text or 'sign in to the app store' in text) and (
            'account that purchased' in text or 'id that purchased' in text):
        return 'purchase_authorization_required'
    if 'sign in to app store' in text or 'sign in to the app store' in text:
        return 'store_sign_in_required'
    return None


def prompt():
    if not engine_path():
        return None
    # The raw system screen and its text never leave this local classifier.
    return classify([s['text'] for s in recognize(display('shot'))['lines']])


def matched(fg, bundle):
    return (fg.get('verified') is True and fg.get('bundle_id')==bundle and
            type(fg.get('pid')) is int and fg['pid']>0)


def installed(bundle):
    return any(app.get('bundle_id')==bundle for app in rpc('apps.search',query=bundle)['apps'])


@read_group()
def readable(bundle,pid):
    fg = rpc('apps.foreground')
    if not matched(fg,bundle) or fg['pid']!=pid:
        return False
    tree=rpc('ui.tree',visible_only=True,max_elements=500,timeout_ms=16000)
    after=rpc('apps.foreground')
    return (tree.get('pid',pid)==pid and matched(after,bundle) and after['pid']==pid
            and any(e.get('label') and e.get('visible',True) for e in tree.get('elements',[])))


def verify(bundle, store=False, timeout=60):
    """Single operator launch, then observation only. Never handle credentials."""
    safe_id(bundle)
    if not installed(bundle):
        return 'not_installed'
    if (state()/'verify-rollback').exists() or guest(
            'test -d "$vm"; test ! -e "$vm/checkout.pending" && echo clear || echo pending').strip()!=b'clear':
        return 'review_pending'
    if not sample().synced:
        return 'check_clocks'
    if store:
        status=store_status()
        if status['reboot_required'] is not False or not status['all_enabled_and_loaded']:
            return 'check_store_services'
    fg=rpc('apps.foreground')
    blocked=prompt()
    if blocked:
        if fg.get('bundle_id')!=bundle:
            return 'system_authorization_prompt'
        return blocked
    if not matched(fg,bundle):
        try:
            rpc('apps.launch',bundle_id=bundle)
        except ValueError:
            # A system prompt may interrupt the launcher. Never send a second request.
            pass
    deadline=time.monotonic()+timeout
    while time.monotonic()<deadline:
        fg=rpc('apps.foreground')
        blocked=prompt()
        if blocked:
            return blocked
        if matched(fg,bundle):
            pid=fg['pid']
            if readable(bundle,pid):
                time.sleep(1)
                return 'verified_native_ui' if readable(bundle,pid) else 'unstable_foreground'
        time.sleep(2)
    return 'launch_unverified'


def cue(bundle, remember):
    """Compare a human-selected, non-secret signed-in landmark locally."""
    from getpass import getpass
    safe_id(bundle)
    path=state()/'session-cues'/bundle
    if remember:
        check(os.isatty(0), 'Use a local terminal.')
        label=getpass('Enter a unique non-secret signed-in UI label (never an account or credential): ')
        check(label.isprintable() and label.strip() and len(label)<=128,'Expected a short UI label.')
        salt=secrets.token_bytes(32)
        wanted=hmac.digest(salt,label.encode(),'sha256')
    else:
        data=path.read_bytes()
        check(len(data)==64, 'Invalid local session cue.')
        salt,wanted=data[:32],data[32:]
    before=rpc('apps.foreground')
    check(matched(before,bundle),'Verify the foreground privately first.')
    tree=rpc('ui.tree',visible_only=True,max_elements=500,timeout_ms=16000)
    after=rpc('apps.foreground')
    check(matched(after,bundle) and after['pid']==before['pid']==tree.get('pid',before['pid'])
          and not tree.get('truncated'), 'Incomplete view or changed process.')
    labels=[e.get('label') for e in tree.get('elements',[]) if e.get('visible',True) and
            not e.get('secure') and 'secure' not in str(e.get('role','')).lower()]
    check(sum(isinstance(v,str) and hmac.compare_digest(hmac.digest(salt,v.encode(),'sha256'),wanted)
              for v in labels)==1,'Signed-in cue missing or ambiguous. Check privately.')
    if remember:
        path.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
        with path.open('xb') as out:
            out.write(salt+wanted)
    return 'cue_visible'
