"""Ni una instalación fallida ni desinstalar deben borrar los mundos. Uso: python test_launcher.py"""
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import launcher


def failed_install(root: Path) -> None:
    """Instala con config.json vacío (como si se hubiera dañado) y sin internet."""
    win = MagicMock(cfg={"installed": {}})
    entry = {"id": "pack", "name": "Pack", "version": "1", "mrpack_url": "https://x/p.mrpack"}
    with (patch.multiple(launcher, INSTANCES_DIR=root / "instances", MC_DIR=root / "mc", DOWNLOADS_DIR=root / "dl"),
          patch.object(launcher, "download_file", side_effect=OSError("sin internet"))):
        try:
            launcher.MainWindow._install(win, entry)
        except OSError:
            return
    raise AssertionError("la instalación debía fallar")


def test_keeps_existing_worlds():
    with tempfile.TemporaryDirectory() as d:
        world = Path(d) / "instances" / "pack" / "saves" / "mundo" / "level.dat"
        world.parent.mkdir(parents=True)
        world.write_text("mundo")
        failed_install(Path(d))
        assert world.read_text() == "mundo"


def test_cleans_new_folder():
    with tempfile.TemporaryDirectory() as d:
        failed_install(Path(d))
        assert not (Path(d) / "instances" / "pack").exists()


def test_uninstall_keeps_worlds():
    with tempfile.TemporaryDirectory() as d:
        game_dir = Path(d) / "pack"
        for sub in ("mods", "saves/mundo"):
            (game_dir / sub).mkdir(parents=True)
        win = MagicMock(current="pack", catalog={"pack": {"name": "Pack"}}, cfg={"installed": {"pack": {}}})
        with (patch.object(launcher, "INSTANCES_DIR", Path(d)), patch.object(launcher, "save_config"),
              patch.object(launcher, "confirm", return_value=True)):
            launcher.MainWindow._uninstall(win)
        assert (game_dir / "saves" / "mundo").exists()
        assert not (game_dir / "mods").exists()
        assert win.cfg["installed"] == {}


if __name__ == "__main__":
    test_uninstall_keeps_worlds()
    test_keeps_existing_worlds()
    test_cleans_new_folder()
    print("OK")
