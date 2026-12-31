# SPDX-License-Identifier: LicenseRef-MITNC-1.0
from hashlib import sha256
from zipfile import ZipFile

import pytest

from tools.prepare_assets import checked_path, restore


def test_restore_from_zip_is_repeatable_offline(tmp_path):
    archive = tmp_path / "assets.zip"
    files = {"menu.png": {"origin": "icons/菜单.png", "sha256": sha256(b"icon").hexdigest()}}
    with ZipFile(archive, "w") as z:
        z.writestr("repository-commit/icons/菜单.png", b"icon")
        z.writestr("other.txt", b"ignored")
    dest = tmp_path / "templates"
    restore(dest, files, archive, "")
    assert [p.name for p in dest.iterdir()] == ["menu.png"]
    assert (dest / "menu.png").read_bytes() == b"icon"
    restore(dest, files, None, "")
    (dest / "menu.png").write_bytes(b"local")
    with pytest.raises(ValueError, match="原文件"):
        restore(dest, files, archive, "")
    assert (dest / "menu.png").read_bytes() == b"local"


def test_bad_digest_blocks_entire_batch(tmp_path):
    (tmp_path / "src").write_bytes(b"ok")
    files = {
        "one": {"origin": "src", "sha256": sha256(b"ok").hexdigest()},
        "two": {"origin": "src", "sha256": sha256(b"wrong").hexdigest()},
    }
    dest = tmp_path / "output"
    with pytest.raises(ValueError, match="校验失败"):
        restore(dest, files, tmp_path, "")
    assert not dest.exists()


@pytest.mark.parametrize("path", ["../x", "/x", "C:/x", r"..\x", "", "."])
def test_invalid_asset_names(path):
    with pytest.raises(ValueError):
        checked_path(path)


def test_windows_update_reconstructs_release_and_excludes_local_state(tmp_path):
    from tools.build import NAME, package_update, private_entry

    def make(version, extra=()):
        path = tmp_path / (version + ".zip")
        with ZipFile(path, "w") as z:
            z.writestr(NAME + "/README.md", f"版本 {version}。")
            z.writestr(NAME + "/" + NAME + ".exe", version)
            z.writestr(NAME + "/LICENSE", "MITNC-1.0")
            z.writestr(NAME + "/_internal/engine.dll", "same")
            for n in extra:
                z.writestr(NAME + "/" + n, "extra")
        return path

    old = make("0.7.2")
    new = make("0.7.3", ("docs/更新说明.md",))
    with ZipFile(package_update(old, new)) as z:
        assert set(z.namelist()) == {
            NAME + "/" + p for p in ("README.md", "LICENSE", NAME + ".exe", "docs/更新说明.md")
        }
        assert z.read(NAME + "/" + NAME + ".exe") == b"0.7.3"
    assert private_entry(NAME + "/realm_shop_visit.json")
    for private in (
        "data/realm_shop_visit.json",
        "DATA/test.bin",
        "../data/a",
        "old.log",
        "models/elysian.onnx",
    ):
        with pytest.raises(ValueError, match="私有"):
            package_update(old, make("0.7.4", (private,)))
    with pytest.raises(ValueError, match="移除"):
        package_update(new, make("0.7.4"))
    with pytest.raises(ValueError, match="更早"):
        package_update(new, old)
