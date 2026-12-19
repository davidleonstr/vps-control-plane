import os
import tarfile
import zipfile

import pytest

URL = "/api/files"

@pytest.fixture()
def tree(app, tmp_path):
    root = tmp_path / "www"
    (root / "shop").mkdir(parents=True)
    (root / "blog").mkdir()
    (root / "shop" / "app.py").write_text("print('one')\n")
    (tmp_path / "secret.txt").write_text("top secret")
    app.config["FILE_LOCAL_ROOTS"] = [str(root)]
    return root

def post(api, action, **data):
    return api.send("POST", f"{URL}/{action}", data)

def test_paths_cannot_leave_the_roots(signed_in, tree):
    api = signed_in("root")
    (tree / "escape").symlink_to(tree.parent)
    for path in (str(tree.parent), f"{tree}/../secret.txt", f"{tree}/escape/secret.txt", "/etc/passwd"):
        assert api.get(f"{URL}/content?path={path}").status_code == 403, path
        assert api.get(f"{URL}/download?path={path}").status_code in (403, 404), path
    assert post(api, "delete", paths=[str(tree)]).status_code == 422
    assert post(api, "symlink", parent=str(tree), name="s", target="/etc").status_code == 403
    assert post(api, "create", parent=str(tree), name="../x", kind="file").status_code == 422

def test_edit_keeps_backup_detects_conflicts_and_audits_hashes(signed_in, tree):
    api, path = signed_in("ops"), str(tree / "shop" / "app.py")
    opened = api.get(f"{URL}/content?path={path}").get_json()
    body = {"path": path, "content": "print('two')\nTOKEN='abc123'\n", "expected_sha256": opened["sha256"]}
    saved = api.send("PUT", f"{URL}/content", body).get_json()
    assert (saved["added"], saved["removed"], saved["backup"]) == (2, 1, "app.py.bak")
    assert (tree / "shop" / "app.py.bak").read_text() == "print('one')\n"
    assert api.send("PUT", f"{URL}/content", body).status_code == 409
    log = signed_in("root").get("/api/audit").get_data(as_text=True)
    assert "files.write" in log and "abc123" not in log

def test_developers_only_see_their_project(signed_in, tree):
    root, dev = signed_in("root"), signed_in("dev")
    assert dev.get(f"{URL}/roots").get_json()["roots"] == []
    assert dev.get(f"{URL}/list?path={tree}").status_code == 403
    dev_id = next(u["id"] for u in root.get("/api/users").get_json()["items"] if u["username"] == "dev")
    assert root.send("PUT", f"{URL}/grants/{dev_id}", {"paths": [str(tree / "shop"), "/etc"]}).status_code == 200
    assert dev.get(f"{URL}/roots").get_json()["roots"] == [str(tree / "shop")]  # /etc is outside the roots
    assert dev.get(f"{URL}/list?path={tree}/shop").status_code == 200
    assert dev.get(f"{URL}/list?path={tree}/blog").status_code == 403
    assert post(dev, "copy", paths=[str(tree / "shop" / "app.py")], destination=str(tree / "blog")).status_code == 403
    assert signed_in("audit").get(f"{URL}/roots").status_code == 403
    assert post(dev, "chown", path=str(tree), owner="deploy", group="deploy").status_code == 403

def test_file_operations(signed_in, tree):
    api = signed_in("root")
    shop = str(tree / "shop")
    assert post(api, "create", parent=shop, name="src", kind="dir").status_code == 201
    assert post(api, "rename", path=f"{shop}/app.py", name="main.py").status_code == 200
    assert post(api, "copy", paths=[f"{shop}/main.py"], destination=shop).status_code == 200
    assert os.path.exists(f"{shop}/main copy.py")
    assert post(api, "move", paths=[f"{shop}/main copy.py"], destination=f"{shop}/src").status_code == 200
    assert post(api, "move", paths=[f"{shop}/src"], destination=f"{shop}/src").status_code == 422
    assert post(api, "chmod", path=f"{shop}/main.py", mode="600").status_code == 200
    assert os.stat(f"{shop}/main.py").st_mode & 0o777 == 0o600
    assert post(api, "chmod", path=f"{shop}/main.py", mode="4755").status_code == 422
    assert post(api, "delete", paths=[f"{shop}/src"]).status_code == 200
    assert not os.path.exists(f"{shop}/src")

def test_chunked_upload_and_download(signed_in, tree):
    api = signed_in("root")
    query = f"parent={tree}&name=data.bin&upload_id={'a' * 32}"
    send = lambda offset, data: api.client.post(
        f"{URL}/upload/chunk?{query}&offset={offset}", data=data,
        headers={**api.csrf(), "Content-Type": "application/octet-stream"})
    assert send(0, b"\x00\x01abc").get_json()["received"] == 5
    assert send(99, b"x").status_code == 409
    assert send(5, b"def").get_json()["received"] == 8
    done = {"parent": str(tree), "name": "data.bin", "upload_id": "a" * 32, "size": 8}
    assert api.send("POST", f"{URL}/upload/finish", done).status_code == 201
    assert api.get(f"{URL}/download?path={tree}/data.bin").data == b"\x00\x01abcdef"
    (tree / "empty").touch()
    assert api.get(f"{URL}/download?path={tree}/empty").data == b""

@pytest.mark.parametrize("kind", ["zip", "tar.gz"])
def test_compress_and_extract(signed_in, tree, kind):
    api = signed_in("root")
    assert post(api, "compress", paths=[str(tree / "shop")], name="bundle", format=kind).status_code == 201
    assert post(api, "extract", path=str(tree / f"bundle.{kind}")).status_code == 201
    assert (tree / "bundle" / "shop" / "app.py").read_text() == "print('one')\n"

def test_extract_next_to_a_same_named_file_uses_a_free_folder(signed_in, tree):
    api, shop = signed_in("root"), tree / "shop"
    assert post(api, "compress", paths=[str(shop / "app.py")], name="app.py", format="zip").status_code == 201
    first = post(api, "extract", path=str(shop / "app.py.zip")).get_json()["path"]
    second = post(api, "extract", path=str(shop / "app.py.zip")).get_json()["path"]
    assert (os.path.basename(first), os.path.basename(second)) == ("app.py extracted", "app.py extracted 2")
    assert (shop / "app.py").is_file()

def test_malicious_archives_are_rejected(signed_in, tree):
    api = signed_in("root")
    with zipfile.ZipFile(tree / "slip.zip", "w") as archive:
        archive.writestr("../../escaped.txt", "x")
    with tarfile.open(tree / "link.tar.gz", "w:gz") as archive:
        member = tarfile.TarInfo("link")
        member.type, member.linkname = tarfile.SYMTYPE, "/etc/passwd"
        archive.addfile(member)
    for name in ("slip.zip", "link.tar.gz"):
        assert post(api, "extract", path=str(tree / name)).get_json()["error"]["code"] == "unsafe_archive"
    assert not (tree.parent / "escaped.txt").exists()
