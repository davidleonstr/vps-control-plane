#!/usr/bin/python3 -I
"""Every filesystem operation of the file manager, in one self-contained script.

Production: installed root:root as /usr/local/libexec/vpscp-files and started
through sudo. It reads the file user and allowed folders from a root-owned
config, drops to that user, then performs a single operation.
Development: the app runs it directly with `--local <root> [<root> ...]`.

Protocol: argv = [--local ROOT... --] OPERATION. stdin = one JSON line, then raw
bytes for uploads. stdout = one JSON object, or raw bytes for `download`.
Only the standard library may be imported.
"""
import difflib
import errno
import grp
import hashlib
import json
import os
import pwd
import re
import shutil
import stat
import sys
import tarfile
import zipfile

CONFIG = "/etc/vps-control-plane/files.conf"
FORBIDDEN = ("/opt/vps-control-plane", "/etc/vps-control-plane", "/proc", "/sys", "/dev")
MAX_EDIT = 2 * 1024 * 1024
MAX_EXTRACT_BYTES = 2 * 1024 ** 3
MAX_EXTRACT_ENTRIES = 20_000
MAX_LIST = 5_000

class Refused(Exception):
    def __init__(self, message: str, code: str = "file_error"):
        super().__init__(message)
        self.code = code

# --- path confinement -------------------------------------------------------

def within(path: str, root: str) -> bool:
    return os.path.commonpath([path, root]) == root

class Jail:
    """Resolves paths and hands out directory descriptors that cannot be redirected."""

    def __init__(self, roots: list[str], scope: list[str] | None = None):
        real = [os.path.realpath(r) for r in roots]
        if scope is not None:  # a developer's project folders, never wider than the roots
            real = [s for s in (os.path.realpath(p) for p in scope) if any(within(s, r) for r in real)]
        self.roots = real

    def check(self, real: str) -> str:
        if any(within(real, f) for f in FORBIDDEN) or not any(within(real, r) for r in self.roots):
            raise Refused("That path is outside your allowed folders.", "forbidden_path")
        return real

    def resolve(self, path: str) -> str:
        """Follow every symlink, then require the result to be inside the jail."""
        if not isinstance(path, str) or not path.startswith("/") or "\0" in path:
            raise Refused("Paths must be absolute.")
        return self.check(os.path.realpath(path))

    def entry(self, path: str) -> str:
        """Like resolve, but the final component is not followed (for rename, delete, lstat)."""
        if not isinstance(path, str) or not path.startswith("/") or "\0" in path:
            raise Refused("Paths must be absolute.")
        parent, name = os.path.split(os.path.normpath(path))
        if name in ("", ".", ".."):
            raise Refused("Invalid file name.")
        return self.check(os.path.join(os.path.realpath(parent), name))

    def removable(self, path: str) -> str:
        real = self.entry(path)
        if real in self.roots:
            raise Refused("A top level folder cannot be changed.")
        return real

    def parent_fd(self, real: str) -> tuple[int, str]:
        """Open the parent of an already resolved path one component at a time, refusing symlinks."""
        parent, name = os.path.split(real)
        descriptor = os.open("/", os.O_PATH | os.O_DIRECTORY)
        try:
            for part in filter(None, parent.split("/")):
                child = os.open(part, os.O_PATH | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=descriptor)
                os.close(descriptor)
                descriptor = child
        except OSError:
            os.close(descriptor)
            raise
        return descriptor, name

    def open_file(self, path: str, flags: int = os.O_RDONLY, mode: int = 0o644) -> int:
        parent, name = self.parent_fd(self.resolve(path))
        try:
            descriptor = os.open(name, flags | os.O_NOFOLLOW | os.O_NONBLOCK, mode, dir_fd=parent)
        finally:
            os.close(parent)
        if not stat.S_ISREG(os.fstat(descriptor).st_mode):
            os.close(descriptor)
            raise Refused("Only regular files can be opened.")
        return descriptor

def valid_name(name: str) -> str:
    if not isinstance(name, str) or name in ("", ".", "..") or "/" in name or "\0" in name or len(name.encode()) > 255:
        raise Refused("Invalid file name.")
    return name

def exists(path: str) -> bool:
    return os.path.lexists(path)

# --- reading ----------------------------------------------------------------

def owner_name(uid: int) -> str:
    try:
        return pwd.getpwuid(uid).pw_name
    except KeyError:
        return str(uid)

def group_name(gid: int) -> str:
    try:
        return grp.getgrgid(gid).gr_name
    except KeyError:
        return str(gid)

def describe(path: str, info: os.stat_result) -> dict:
    kind = "link" if stat.S_ISLNK(info.st_mode) else "dir" if stat.S_ISDIR(info.st_mode) else "file"
    item = {
        "name": os.path.basename(path), "path": path, "type": kind, "size": info.st_size,
        "modified": info.st_mtime, "mode": f"{stat.S_IMODE(info.st_mode):04o}",
        "permissions": stat.filemode(info.st_mode),
        "owner": owner_name(info.st_uid), "group": group_name(info.st_gid),
    }
    if kind == "link":
        item["target"] = os.readlink(path)
        item["directory"] = os.path.isdir(path)
    return item

def op_roots(jail, params):
    return {"roots": [r for r in jail.roots if os.path.isdir(r)]}

def op_list(jail, params):
    real = jail.resolve(params["path"])
    items, truncated = [], False
    with os.scandir(real) as entries:
        for entry in entries:
            if len(items) >= MAX_LIST:
                truncated = True
                break
            try:
                items.append(describe(entry.path, entry.stat(follow_symlinks=False)))
            except OSError:
                continue
    return {"path": real, "items": items, "truncated": truncated}

def read_text(jail, path: str) -> tuple[bytes, str]:
    with os.fdopen(jail.open_file(path), "rb") as handle:
        data = handle.read(MAX_EDIT + 1)
    if len(data) > MAX_EDIT:
        raise Refused("Files larger than 2 MiB cannot be edited. Download it instead.", "too_large")
    try:
        if b"\0" in data:
            raise UnicodeDecodeError("utf-8", b"", 0, 1, "binary")
        return data, data.decode("utf-8")
    except UnicodeDecodeError as error:
        raise Refused("This is a binary or non UTF-8 file. Download it instead.", "binary") from error

def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()

def op_read(jail, params):
    data, text = read_text(jail, params["path"])
    return {"path": jail.resolve(params["path"]), "content": text, "sha256": digest(data)}

def op_download(jail, params):
    with os.fdopen(jail.open_file(params["path"]), "rb") as handle:
        shutil.copyfileobj(handle, sys.stdout.buffer, 1024 * 1024)
    return None

# --- writing ----------------------------------------------------------------

def replace_file(parent: int, name: str, data: bytes, mode: int) -> None:
    """Write beside the destination and rename over it, so readers never see half a file."""
    temporary = f".vpscp-{os.urandom(8).hex()}"
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=parent)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(data)
            os.fchmod(handle.fileno(), mode)
            handle.flush()
            os.fsync(handle.fileno())
        os.rename(temporary, name, src_dir_fd=parent, dst_dir_fd=parent)
    finally:
        try:
            os.unlink(temporary, dir_fd=parent)
        except FileNotFoundError:
            pass

def op_write(jail, params):
    real = jail.resolve(params["path"])
    new = params["content"].encode("utf-8")
    if len(new) > MAX_EDIT:
        raise Refused("Files larger than 2 MiB cannot be saved from the editor.", "too_large")
    old, old_text = read_text(jail, real)
    if digest(old) != params["expected_sha256"]:
        raise Refused("The file changed on the server after you opened it.", "conflict")
    info = os.stat(real, follow_symlinks=False)
    parent, name = jail.parent_fd(real)
    try:
        backup = None
        if params.get("backup", True):
            backup = f"{name}.bak"
            replace_file(parent, backup, old, stat.S_IMODE(info.st_mode))
        replace_file(parent, name, new, stat.S_IMODE(info.st_mode))
    finally:
        os.close(parent)
    changes = list(difflib.unified_diff(old_text.splitlines(), params["content"].splitlines(), n=0, lineterm=""))[2:]
    return {
        "path": real, "sha256": digest(new), "previous_sha256": digest(old),
        "added": sum(line.startswith("+") for line in changes),
        "removed": sum(line.startswith("-") for line in changes),
        "backup": backup,
    }

def op_create(jail, params):
    real = jail.entry(os.path.join(params["parent"], valid_name(params["name"])))
    parent, name = jail.parent_fd(real)
    try:
        if params["kind"] == "dir":
            os.mkdir(name, 0o755, dir_fd=parent)
        else:
            os.close(os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644, dir_fd=parent))
    finally:
        os.close(parent)
    return {"path": real}

def op_symlink(jail, params):
    link = jail.entry(os.path.join(params["parent"], valid_name(params["name"])))
    jail.resolve(params["target"])  # links may only point inside the allowed folders
    parent, name = jail.parent_fd(link)
    try:
        os.symlink(params["target"], name, dir_fd=parent)
    finally:
        os.close(parent)
    return {"path": link}

def destination_for(jail, source: str, directory: str) -> str:
    target = jail.entry(os.path.join(jail.resolve(directory), os.path.basename(source)))
    if exists(target):
        raise Refused(f"{os.path.basename(target)} already exists at the destination.", "exists")
    if os.path.isdir(source) and not os.path.islink(source) and within(target, source):
        raise Refused("A folder cannot be placed inside itself.")
    return target

def move(jail, source: str, target: str) -> None:
    source_fd, source_name = jail.parent_fd(source)
    target_fd, target_name = jail.parent_fd(target)
    try:
        os.rename(source_name, target_name, src_dir_fd=source_fd, dst_dir_fd=target_fd)
    except OSError as error:
        if error.errno != errno.EXDEV:
            raise
        shutil.move(source, target)
    finally:
        os.close(source_fd)
        os.close(target_fd)

def op_rename(jail, params):
    source = jail.removable(params["path"])
    target = jail.entry(os.path.join(os.path.dirname(source), valid_name(params["name"])))
    if exists(target):
        raise Refused("That name is already in use.", "exists")
    move(jail, source, target)
    return {"path": target}

def op_move(jail, params):
    pairs = []
    for path in params["paths"]:
        source = jail.removable(path)
        pairs.append((source, destination_for(jail, source, params["destination"])))
    for source, target in pairs:
        move(jail, source, target)
    return {"paths": [t for _, t in pairs]}

def op_copy(jail, params):
    pairs = []
    for path in params["paths"]:
        source = jail.entry(path)
        if os.path.dirname(source) == jail.resolve(params["destination"]):  # duplicate in place
            stem, extension = os.path.splitext(os.path.basename(source))
            target, number = os.path.join(os.path.dirname(source), f"{stem} copy{extension}"), 2
            while exists(target):
                target = os.path.join(os.path.dirname(source), f"{stem} copy {number}{extension}")
                number += 1
            jail.entry(target)
        else:
            target = destination_for(jail, source, params["destination"])
        pairs.append((source, target))
    for source, target in pairs:
        if os.path.isdir(source) and not os.path.islink(source):
            shutil.copytree(source, target, symlinks=True)
        else:
            shutil.copy2(source, target, follow_symlinks=False)
    return {"paths": [t for _, t in pairs]}

def op_delete(jail, params):
    targets = [jail.removable(p) for p in params["paths"]]
    for target in targets:
        parent, name = jail.parent_fd(target)
        try:
            if stat.S_ISDIR(os.stat(name, dir_fd=parent, follow_symlinks=False).st_mode):
                shutil.rmtree(name, dir_fd=parent)
            else:
                os.unlink(name, dir_fd=parent)
        finally:
            os.close(parent)
    return {"paths": targets}

def op_chmod(jail, params):
    mode = int(params["mode"], 8)
    if mode & 0o6000:
        raise Refused("Set-user-ID and set-group-ID bits cannot be applied from the panel.")
    real = jail.removable(params["path"])
    if os.path.islink(real):
        raise Refused("Change the permissions of the link target instead.")
    parent, name = jail.parent_fd(real)
    try:
        descriptor = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
        try:
            info = os.fstat(descriptor)
            keep = info.st_mode & stat.S_ISGID if stat.S_ISDIR(info.st_mode) else 0
            os.fchmod(descriptor, mode | keep)
        finally:
            os.close(descriptor)
    finally:
        os.close(parent)
    return {"path": real, "previous": f"{stat.S_IMODE(info.st_mode):04o}", "mode": params["mode"]}

def regular_account(uid: int) -> bool:
    web = next((u.pw_uid for u in pwd.getpwall() if u.pw_name == "www-data"), None)
    return (uid >= 1000 and uid != 65534) or uid == web

def regular_group(gid: int) -> bool:
    web = next((g.gr_gid for g in grp.getgrall() if g.gr_name == "www-data"), None)
    return (gid >= 1000 and gid != 65534) or gid == web

def op_chown(jail, params):
    """The one operation that keeps root. Restricted to regular accounts on both sides."""
    real = jail.removable(params["path"])
    try:
        uid = pwd.getpwnam(params["owner"]).pw_uid
        gid = grp.getgrnam(params["group"]).gr_gid
    except KeyError as error:
        raise Refused("Unknown user or group.") from error
    if not regular_account(uid) or not regular_group(gid):
        raise Refused("Ownership can only be given to regular users or www-data.")
    parent, name = jail.parent_fd(real)
    try:
        descriptor = os.open(name, os.O_PATH | os.O_NOFOLLOW, dir_fd=parent)
        try:
            info = os.fstat(descriptor)
            if stat.S_ISLNK(info.st_mode):
                raise Refused("Ownership of links cannot be changed.")
            if not regular_account(info.st_uid):
                raise Refused("Files owned by system accounts cannot be reassigned.")
            if stat.S_ISREG(info.st_mode) and (info.st_nlink > 1 or info.st_mode & 0o6000):
                raise Refused("Hard linked and set-ID files cannot be reassigned.")
            os.chown(name, uid, gid, dir_fd=parent, follow_symlinks=False)
        finally:
            os.close(descriptor)
    finally:
        os.close(parent)
    return {"path": real, "previous": f"{owner_name(info.st_uid)}:{group_name(info.st_gid)}",
            "owner": f"{params['owner']}:{params['group']}"}

# --- uploads ----------------------------------------------------------------

def upload_paths(jail, params) -> tuple[str, str]:
    if not re.fullmatch(r"[a-f0-9]{32}", params["upload_id"]):
        raise Refused("Invalid upload.")
    name = valid_name(params["name"])
    target = jail.entry(os.path.join(jail.resolve(params["parent"]), name))
    return target, f".vpscp-upload-{params['upload_id']}"

def op_upload_chunk(jail, params):
    target, part = upload_paths(jail, params)
    data = sys.stdin.buffer.read()
    parent, _ = jail.parent_fd(target)
    try:
        flags = os.O_WRONLY | os.O_NOFOLLOW | (os.O_CREAT | os.O_EXCL if params["offset"] == 0 else 0)
        descriptor = os.open(part, flags, 0o644, dir_fd=parent)
        try:
            if os.fstat(descriptor).st_size != params["offset"]:
                raise Refused("Upload chunks arrived out of order.", "conflict")
            view = memoryview(data)
            while view:
                view = view[os.pwrite(descriptor, view, os.fstat(descriptor).st_size):]
            return {"received": os.fstat(descriptor).st_size}
        finally:
            os.close(descriptor)
    finally:
        os.close(parent)

def op_upload_finish(jail, params):
    target, part = upload_paths(jail, params)
    parent, name = jail.parent_fd(target)
    try:
        if os.stat(part, dir_fd=parent, follow_symlinks=False).st_size != params["size"]:
            raise Refused("The upload is incomplete.", "conflict")
        if exists(target) and not params.get("overwrite"):
            raise Refused(f"{name} already exists.", "exists")
        os.rename(part, name, src_dir_fd=parent, dst_dir_fd=parent)
    finally:
        os.close(parent)
    return {"path": target}

def op_upload_abort(jail, params):
    target, part = upload_paths(jail, params)
    parent, _ = jail.parent_fd(target)
    try:
        os.unlink(part, dir_fd=parent)
    except FileNotFoundError:
        pass
    finally:
        os.close(parent)
    return {}

# --- archives ---------------------------------------------------------------

def walk(path: str):
    """Yield a path and everything below it. Links are skipped so nothing outside is archived."""
    if os.path.islink(path):
        return
    yield path
    if os.path.isdir(path):
        for name in sorted(os.listdir(path)):
            yield from walk(os.path.join(path, name))

def op_compress(jail, params):
    sources = [jail.resolve(p) for p in params["paths"]]
    kind = params["format"]
    name = valid_name(params["name"])
    if not name.endswith(f".{kind}"):
        name += f".{kind}"
    base = os.path.dirname(sources[0])
    target = jail.entry(os.path.join(base, name))
    if exists(target):
        raise Refused(f"{name} already exists.", "exists")
    members = [p for source in sources for p in walk(source) if p != target]
    try:
        if kind == "zip":
            with zipfile.ZipFile(target, "x", zipfile.ZIP_DEFLATED) as archive:
                for member in members:
                    archive.write(member, os.path.relpath(member, base))
        else:
            with tarfile.open(target, "x:gz") as archive:
                for member in members:
                    archive.add(member, os.path.relpath(member, base), recursive=False)
    except BaseException:
        if exists(target):
            os.unlink(target)
        raise
    return {"path": target, "entries": len(members)}

def safe_member(name: str) -> str:
    clean = os.path.normpath(name)
    if os.path.isabs(name) or clean == ".." or clean.startswith("../") or "\0" in name:
        raise Refused(f"The archive contains an unsafe path: {name[:100]}", "unsafe_archive")
    return clean

def archive_members(path: str):
    """Return (archive, [(name, is_dir, size, opener)]) after rejecting special entries."""
    if zipfile.is_zipfile(path) and path.lower().endswith(".zip"):
        archive = zipfile.ZipFile(path)
        members = []
        for info in archive.infolist():
            if stat.S_ISLNK(info.external_attr >> 16):
                raise Refused("Archives containing links cannot be extracted.", "unsafe_archive")
            members.append((safe_member(info.filename), info.is_dir(), info.file_size,
                            lambda i=info: archive.open(i)))
        return archive, members
    if path.lower().endswith((".tar.gz", ".tgz")):
        archive = tarfile.open(path, "r:gz")
        members = []
        for info in archive:
            if not (info.isfile() or info.isdir()):
                raise Refused("Archives containing links or devices cannot be extracted.", "unsafe_archive")
            members.append((safe_member(info.name), info.isdir(), info.size,
                            lambda i=info: archive.extractfile(i)))
            if len(members) > MAX_EXTRACT_ENTRIES:
                break
        return archive, members
    raise Refused("Only .zip, .tar.gz and .tgz archives can be extracted.")

def op_extract(jail, params):
    source = jail.resolve(params["path"])
    base = os.path.basename(source)
    folder = re.sub(r"\.(zip|tar\.gz|tgz)$", "", base, flags=re.IGNORECASE)
    # Never merge into something that exists: pick the next free folder name instead.
    name, number = folder, 2
    while exists(os.path.join(os.path.dirname(source), name)):
        name, number = f"{folder} extracted" if number == 2 else f"{folder} extracted {number - 1}", number + 1
    target = jail.entry(os.path.join(os.path.dirname(source), name))
    archive, members = archive_members(source)
    with archive:
        if len(members) > MAX_EXTRACT_ENTRIES or sum(m[2] for m in members) > MAX_EXTRACT_BYTES:
            raise Refused("The archive is too large to extract from the panel.", "too_large")
        os.mkdir(target, 0o755)
        try:
            written = 0
            for name, is_dir, _, opener in members:
                if name == ".":
                    continue
                path = os.path.join(target, name)
                os.makedirs(path if is_dir else os.path.dirname(path), 0o755, exist_ok=True)
                if is_dir:
                    continue
                with opener() as source_file, open(path, "xb") as output:
                    while chunk := source_file.read(1024 * 1024):
                        written += len(chunk)
                        if written > MAX_EXTRACT_BYTES:  # declared sizes can lie
                            raise Refused("The archive is too large to extract.", "too_large")
                        output.write(chunk)
        except BaseException:
            shutil.rmtree(target, ignore_errors=True)
            raise
    return {"path": target, "entries": len(members)}

OPERATIONS = {name[3:]: value for name, value in globals().items() if name.startswith("op_")}

# --- entry point ------------------------------------------------------------

def load_config() -> tuple[str, list[str]]:
    with open(CONFIG, encoding="utf-8") as handle:
        info = os.fstat(handle.fileno())
        if info.st_uid != 0 or info.st_mode & 0o022:
            raise Refused("The file manager configuration must be writable only by root.")
        pairs = [line.strip().split("=", 1) for line in handle if "=" in line and not line.startswith("#")]
    user = next((value for key, value in pairs if key == "user"), "")
    roots = [value for key, value in pairs if key == "root"]
    if not user or not roots:
        raise Refused("The file manager is not configured.", "disabled")
    return user, roots

def become(user: str) -> None:
    account = pwd.getpwnam(user)
    if account.pw_uid < 1000 or account.pw_uid == 65534:
        raise Refused("The file user must be a regular account.")
    os.initgroups(account.pw_name, account.pw_gid)
    os.setgid(account.pw_gid)
    os.setuid(account.pw_uid)

def leave_service_sandbox() -> None:
    try:
        if os.readlink("/proc/self/ns/mnt") != os.readlink("/proc/1/ns/mnt"):
            namespace = os.open("/proc/1/ns/mnt", os.O_RDONLY)
            os.setns(namespace, os.CLONE_NEWNS)
            os.close(namespace)
    except OSError:
        pass  # restricted hosts: stay in the narrower view

def refuse_test_mode():
    """The installed copy runs as root through sudo: the test options must never work there."""
    if os.path.basename(__file__).startswith("vpscp-"):
        raise Refused("Test options are not available in the installed helper.")

def main(argv: list[str]) -> int:
    local = argv[:1] == ["--local"]
    try:
        if local:
            refuse_test_mode()
            split = argv.index("--")
            roots, argv = argv[1:split], argv[split + 1:]
        if len(argv) != 1 or argv[0] not in OPERATIONS:
            raise Refused("Unknown operation.")
        operation = argv[0]
        header = sys.stdin.buffer.readline(8 * MAX_EDIT)
        params = json.loads(header or b"{}")
        if not local:
            user, roots = load_config()
            leave_service_sandbox()
            if operation != "chown":
                become(user)
        os.umask(0o022)
        result = OPERATIONS[operation](Jail(roots, params.get("scope")), params)
    except Refused as error:
        result = {"error": str(error), "code": error.code}
    except FileNotFoundError:
        result = {"error": "The file or folder no longer exists.", "code": "not_found"}
    except FileExistsError:
        result = {"error": "Something with that name already exists.", "code": "exists"}
    except PermissionError:
        result = {"error": "The file user does not have permission for this.", "code": "permission_denied"}
    except (OSError, shutil.Error, zipfile.BadZipFile, tarfile.TarError) as error:
        result = {"error": getattr(error, "strerror", None) or "The operation failed.", "code": "file_error"}
    except (KeyError, ValueError, TypeError):
        result = {"error": "Invalid request.", "code": "file_error"}
    if result is None:
        return 0
    failed = "error" in result
    (sys.stderr if failed and argv[-1:] == ["download"] else sys.stdout).write(json.dumps(result))
    return 1 if failed else 0

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
