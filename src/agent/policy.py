"""Shared controls for a native UI session. No recipe can grant permissions."""
import hashlib
import json
import os
import platform
import re
import secrets
import subprocess
import time
from ipa import safe_id
from phone import guest, read_group, rpc
from profiles import state


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def allowed(bundle):
    ids = os.getenv('VIRT_IOS_APPS')
    if ids is not None and bundle not in {safe_id(s.strip()) for s in ids.split(',')}:
        return False
    return True


def target(bundle):
    require(allowed(safe_id(bundle)), 'This bundle is outside the configured native app scope.')
    return bundle


def active():
    fg = rpc('apps.foreground')
    require(fg.get('verified') is True and type(fg.get('pid')) is int and fg['pid'] > 0,
            'Cannot verify the foreground app.')
    return target(fg.get('bundle_id')), fg['pid']


@read_group()
def snapshot(bundle):
    app, pid = active()
    require(app == target(bundle), 'Unexpected foreground. Read the screen again.')
    tree = rpc('ui.tree', visible_only=True, max_elements=500, timeout_ms=16000)
    require((app, pid) == active() and tree.get('pid',pid) == pid,
            'Foreground changed during inspection.')
    rows = tree.get('elements', [])
    require(not tree.get('truncated') and len(rows) < 500 and
            tree.get('count', len(rows)) == len(rows) and tree.get('action_eligible', True),
            'Incomplete UI tree. Use the local viewer.')
    return dict(app=app, pid=pid, elements=rows)


def text_of(rows):
    return [' '.join(str(e.get(k) or '') for k in ('label','value','identifier')).strip()
            for e in rows]


# English fallback, intentionally independent of the loaded recipe.
SENSITIVE = re.compile(
    r'\b(place (?:your |my |the )?order|confirm (?:and pay|order|purchase|payment)|'
    r'pay (?:now|with)|buy now|submit order|order now|complete (?:purchase|order)|'
    r'send order|slide to (?:pay|order)|subscribe now|erase all|delete account|'
    r'send invitation|send invite|send message|submit application|apply now|share now|'
    r'transfer funds|send money|confirm transfer)\b', re.I)
FINAL_BUTTON = re.compile(r'^(send|buy|pay|delete|erase|purchase|subscribe|post|publish|transfer|submit|allow)$', re.I)


SOCIAL_BUTTON = re.compile(r'^(share|connect|follow|unfollow|like|repost|invite|apply|join|accept|comment|reply)(?:\s.*)?$',re.I)


def navigation_text(lines, selected=None):
    require(not SENSITIVE.search(' '.join(' '.join(lines).split())) and
            not any(SOCIAL_BUTTON.fullmatch(line.strip()) for line in ([selected] if selected else lines)) and
            not any(FINAL_BUTTON.fullmatch(line.strip()) for line in lines),
            'Potential commitment. Review this action with the operator or go Home.')


def unique(rows, label, clickable=False):
    matches = [e for e in rows if (not clickable or e.get('clickable')) and
               any(str(e.get(k,'')).casefold() == label.casefold()
                   for k in ('label','value','identifier'))]
    require(label.strip() and len(matches) == 1 and matches[0].get('visible', True) and
            matches[0].get('enabled', True) and
            str(matches[0].get('label','')).casefold() == label.casefold(),
            'Need one enabled exact label without competing selectors.')
    return matches[0]


def pending():
    return (state()/'verify-rollback').exists() or guest('test -d "$vm"; if test -e "$vm/checkout.pending"; then echo yes; else echo no; fi').strip() != b'no'


def writable():
    require(os.getenv('VIRT_IOS_READ_ONLY','0') == '0', 'Read-only session.')


def ready():
    writable()
    require(not pending(), 'A previous action requires manual verification. Do not repeat.')


def approve(message):
    if platform.system() == 'Darwin':
        cmd = ['build/approve']
    else:
        cmd = ['zenity','--text-info','--title=Virt-IOS action review','--width=640','--height=760',
               '--checkbox=I verified the virtual screen and authorize this action','--ok-label=Approve once']
    try:
        return subprocess.run(cmd, input=message.encode(), stdout=subprocess.DEVNULL,
                              timeout=120, check=False).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def evidence(bundle, label, expected):
    snap = snapshot(bundle)
    rows = snap['elements']
    button = unique(rows, label)
    require(str(button.get('role','')).lower() in ('button','axbutton'), 'Expected a button.')
    visible = [' '.join(str(row.get(k) or '') for k in ('label','value')).strip()
               for row in rows if row.get('visible', True)]
    require(all(sum(s == t for t in visible) == 1 for s in expected),
            'Each review line must appear exactly once in the current view.')
    fingerprint = hashlib.sha256(json.dumps(snap, sort_keys=True).encode()).digest()
    return fingerprint, '\n'.join(visible)


class Reviews:
    """One expiring request per stdio server. Persist uncertainty before input."""
    def __init__(self):
        self.request = None

    def prepare(self, bundle, label, summary, expected):
        self.request = None
        ready()
        require(1 <= len(expected) <= 24 and len(set(expected)) == len(expected)
                and all(s.strip() and len(s) <= 1024 and s.isprintable()
                        for s in (label, summary, *expected)), 'Use distinct visible review lines.')
        digest, visible = evidence(bundle, label, expected)
        token = secrets.token_urlsafe(24)
        self.request = (token, time.monotonic(), bundle, label, summary, tuple(expected), digest)
        return dict(review_id=token, expires_seconds=180, action=label, app=bundle,
                    summary=summary, matched=expected, submitted=False)

    def commit(self, token):
        require(self.request and token.isascii() and secrets.compare_digest(self.request[0], token),
                'Missing or consumed review.')
        _, created, app, label, summary, lines, digest = self.request
        self.request = None

        def verify():
            ready()
            now, visible = evidence(app, label, lines)
            require(now == digest and time.monotonic()-created < 180, 'Expired or changed view.')
            return visible

        visible = verify()
        prompt = (f'App   {app}\nAction   {label}\n\nAgent summary\n{summary}\n\n'
                  f'Visible app content (untrusted)\n{visible}\n\nVerify the action on the virtual phone.')
        require(approve(prompt), 'Local approval was declined or unavailable.')
        verify()
        guest('umask 077; mkdir "$vm/checkout.pending"; sync -f "$vm"')
        try:
            reply = rpc('ui.tap_element', text=label, match='exact', role='button')
        except Exception as error:
            raise RuntimeError('Outcome unknown. Verify manually. Never retry blindly.') from error
        return dict(input_reported=bool(reply.get('tapped')), outcome_verified=False,
                    next_step='Inspect the result. The operator must resolve the pending action locally.')
