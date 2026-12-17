"""Read only the package manifest and executable headers. Never extract a Store archive."""
import plistlib
import re
import struct
import zipfile


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


def safe_id(value):
    check(isinstance(value, str) and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9.-]{0,254}', value),
          "Invalid bundle identifier")
    return value


def slices(z, entry, main):
    with z.open(entry) as fp:
        head = fp.read(8)
        check(len(head) == 8, "Short executable")
        magic, count = struct.unpack('>II', head)
        if magic in (0xcafebabe, 0xcafebabf):
            check(0 < count <= 32, "Invalid fat header")
            fmt = '>IIQQII' if magic == 0xcafebabf else '>IIIII'
            width = struct.calcsize(fmt)
            data = fp.read(count * width)
            check(len(data) == count * width, "Truncated fat header")
            parts = sorted((x[2], x[3]) for x in struct.iter_unpack(fmt, data) if x[0] == 0x100000c)
        else:
            parts = [(0, entry.file_size)]
        check(parts, "No ARM64 slice")
        result = []
        for offset, size in parts:
            check(32 <= size <= entry.file_size - offset, "Invalid slice bounds")
            fp.seek(offset)
            magic, cpu, subtype, kind, count, ncmd, _, _ = struct.unpack('<8I', fp.read(32))
            check(magic == 0xfeedfacf and cpu == 0x100000c, "Not ARM64 Mach-O")
            check(not main or kind == 2, "Not an executable")
            check(count <= 8192 and ncmd <= min(size-32, 4 << 20), "Excessive load commands")
            commands = fp.read(ncmd)
            pos, platform, cryptid = 0, None, 0
            for _ in range(count):
                check(pos+8 <= ncmd, "Truncated load command")
                cmd, length = struct.unpack_from('<II', commands, pos)
                check(length >= 8 and pos+length <= ncmd, "Invalid load command")
                if cmd == 0x32:
                    check(length >= 24, "Short build command")
                    platform = struct.unpack_from('<I', commands, pos+8)[0]
                if cmd == 0x25:
                    platform = 2
                if cmd in (0x2c, 0x21):
                    check(length >= 20, "Short encryption info")
                    cryptid |= struct.unpack_from('<I', commands, pos+16)[0]
                pos += length
            check(pos == ncmd, "Inconsistent load commands")
            check(platform == 2, f"Mach-O platform {platform}, expected iPhoneOS")
            result.append(('arm64e' if subtype & 0xffffff == 2 else 'arm64', cryptid))
        return result


def inspect_ipa(path):
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        check(len(names) == len(set(names)), "Duplicate ZIP paths")
        check(not any(n.startswith('/') or '..' in n.split('/') or '\\' in n for n in names),
              "Invalid archive path")
        manifests = [n for n in names if re.fullmatch(r'Payload/[^/]+\.app/Info\.plist', n)]
        check(len(manifests) == 1, "Expected one top-level iPhone app")
        name = manifests[0]
        check(z.getinfo(name).file_size < 4 << 20, "Oversized Info.plist")
        info = plistlib.loads(z.read(name))
        check('iPhoneOS' in info.get('CFBundleSupportedPlatforms', []), "Expected an iPhoneOS build")
        root = name[:-len('Info.plist')]
        exe = info['CFBundleExecutable']
        check(exe and '/' not in exe and exe not in ('.','..'), "Invalid executable path")
        main = root + exe
        arch = slices(z, z.getinfo(main), True)
        encrypted = int(any(flag for _, flag in arch))
        total = 1
        for f in z.infolist():
            if not f.filename.startswith(root) or f.filename in (main, name) or f.is_dir():
                continue
            if f.filename.startswith(root+'Watch/'):
                continue
            # Embedded executable paths can differ from their bundle names.
            if f.filename.endswith('.dylib'):
                binary = f
            elif re.search(r'\.(framework|appex|app)/Info\.plist$', f.filename):
                check(f.file_size < 4 << 20, "Oversized embedded manifest")
                child = plistlib.loads(z.read(f)).get('CFBundleExecutable')
                if not child:
                    continue
                check('/' not in child, "Invalid embedded executable")
                binary = z.getinfo(f.filename[:-len('Info.plist')] + child)
            else:
                continue
            encrypted += int(any(flag for _,flag in slices(z,binary,False)))
            total += 1
        return dict(bundle=safe_id(info['CFBundleIdentifier']),
                    version=info['CFBundleShortVersionString'], minimum=info['MinimumOSVersion'],
                    platform='iPhoneOS', slices=[dict(arch=a,cryptid=c) for a,c in arch],
                    binaries=total, encrypted=encrypted)
