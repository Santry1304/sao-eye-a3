import os, gc, hashlib, binascii, json

folder = '.sao-hal-20261206'
gc.collect()

def exists(path):
    try:
        os.stat(path)
        return True
    except OSError:
        return False

def digest(path):
    if not exists(path):
        return None
    h = hashlib.sha256()
    buf = bytearray(1024)
    view = memoryview(buf)
    with open(path, 'rb') as f:
        while True:
            count = f.readinto(buf)
            if not count:
                break
            h.update(view[:count])
    return binascii.hexlify(h.digest()).decode()

def preflight():
    if 'rp2040' not in os.uname().machine.lower():
        raise ValueError('WRONG_BOARD')
    main = 'main.py' if exists('main.py') else folder + '/main.py.bak'
    if not exists(main) or not exists('display_config.py') or not exists('st7735.py'):
        raise ValueError('NO_SAO_ECO')
    with open(main, 'rb') as f:
        if b'from eye import' not in f.read(2048):
            raise ValueError('NO_SAO_ECO')
    with open('st7735.py', 'rb') as f:
        if b'def show_changed(' not in f.read():
            raise ValueError('NO_SAO_ECO')
    if not exists(folder):
        os.mkdir(folder)
    needed = []
    for name, sha in manifest:
        installed = digest(name)
        if installed == sha:
            continue
        backup = digest(folder + '/' + name + '.bak')
        if installed is not None and backup is not None and installed != backup:
            raise ValueError('BACKUP_CONFLICT: ' + name)
        needed.append(name)
    return needed

def stage(name, data):
    if name not in needed:
        raise ValueError('UNKNOWN_STAGE')
    with open(folder + '/' + name + '.new', 'ab') as out:
        block = binascii.a2b_base64(data)
        if out.write(block) != len(block):
            raise OSError('SHORT_WRITE')

def install():
    for name, sha in manifest:
        if name in needed and digest(folder + '/' + name + '.new') != sha:
            raise ValueError('SHA_MISMATCH: ' + name)
    touched = []
    try:
        for name in needed:
            staged = folder + '/' + name + '.new'
            backup = folder + '/' + name + '.bak'
            touched.append(name)
            if exists(name):
                if exists(backup):
                    os.remove(name)
                else:
                    os.rename(name, backup)
            os.rename(staged, name)
        for name, sha in manifest:
            if digest(name) != sha:
                raise ValueError('INSTALLED_SHA_MISMATCH: ' + name)
        if hasattr(os, 'sync'):
            os.sync()
    except Exception:
        for name in reversed(touched):
            backup = folder + '/' + name + '.bak'
            if exists(backup):
                if exists(name):
                    os.remove(name)
                os.rename(backup, name)
            elif exists(name) and not exists(folder + '/' + name + '.new'):
                os.remove(name)
        raise
    print('VERIFIED')

needed = preflight()
print(json.dumps(needed))
