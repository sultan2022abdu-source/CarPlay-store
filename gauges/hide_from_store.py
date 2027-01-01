"""ينقل تطبيق العدادات من قائمة المتجر إلى ملف تحديث مستقل.

يرفع صاحب المتجر التطبيق بالطريقة المعتادة، فيضاف إلى apps/store.json.
هذا السكربت يحذفه من القائمة ويكتب بياناته في gauges/update.json.
"""
import hashlib
import io
import json
import os
import struct
import sys
import urllib.request
import zipfile

PACKAGE = "com.abusultan.mjgauges"
STORE = "apps/store.json"
UPDATE = "gauges/update.json"


def manifest_info(apk):
    """(package, versionCode, versionName) من AndroidManifest.xml الثنائي."""
    b = zipfile.ZipFile(io.BytesIO(apk)).read("AndroidManifest.xml")
    strings, o = [], 8
    while o < len(b):
        kind, head, size = struct.unpack_from("<HHI", b, o)
        if kind == 0x0001:  # string pool
            count, _, flags, start, _ = struct.unpack_from("<5I", b, o + 8)
            for i in range(count):
                p = o + start + struct.unpack_from("<I", b, o + head + 4 * i)[0]
                if flags & 0x100:  # UTF-8
                    p += 2 if b[p] & 0x80 else 1
                    n = b[p]
                    p += 1
                    if n & 0x80:
                        n = (n & 0x7F) << 8 | b[p]
                        p += 1
                    strings.append(b[p:p + n].decode("utf-8", "replace"))
                else:
                    n = struct.unpack_from("<H", b, p)[0]
                    strings.append(b[p + 2:p + 2 + 2 * n].decode("utf-16le", "replace"))
        elif kind == 0x0102:  # start element
            if strings[struct.unpack_from("<I", b, o + 20)[0]] == "manifest":
                attrs = {}
                for i in range(struct.unpack_from("<H", b, o + 28)[0]):
                    _, name, _, _, typ, data = struct.unpack_from("<IIIHHI", b, o + 36 + 20 * i)
                    attrs[strings[name]] = strings[data] if typ >> 8 == 3 else data
                return attrs["package"], attrs["versionCode"], str(attrs.get("versionName", ""))
        o += size
    raise ValueError("no manifest element")


def write_json(path, value):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(value, f, ensure_ascii=False, indent=2)
        f.write("\n")


def publish(entry):
    repo = os.environ["GITHUB_REPOSITORY"].lower()
    url = entry["url"]
    if not url.lower().startswith((f"https://github.com/{repo}/", f"https://raw.githubusercontent.com/{repo}/")):
        raise ValueError("the APK address is outside this repository: " + url)
    with urllib.request.urlopen(url, timeout=120) as r:
        apk = r.read()
    package, code, name = manifest_info(apk)
    if package != PACKAGE:
        raise ValueError("the uploaded APK is " + package)
    if os.path.exists(UPDATE):
        with open(UPDATE, encoding="utf-8") as f:
            current = json.load(f)["versionCode"]
        if code < current:
            raise ValueError(f"version {code} is older than the published {current}")
    write_json(UPDATE, {
        "package": package,
        "version": name,
        "versionCode": code,
        "size": len(apk),
        "sha256": hashlib.sha256(apk).hexdigest(),
        "url": url,
    })
    print("published", name, code)


def main():
    with open(STORE, encoding="utf-8") as f:
        store = json.load(f)
    found = [a for a in store["apps"] if a.get("package") == PACKAGE]
    if not found:
        print("not listed, nothing to do")
        return 0
    # الحذف من القائمة يتم حتى لو فشل نشر التحديث
    store["apps"] = [a for a in store["apps"] if a.get("package") != PACKAGE]
    write_json(STORE, store)
    try:
        publish(found[-1])
    except Exception as e:
        print(f"::error::update not published: {e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
