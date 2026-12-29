"""Comprobaciones rápidas del launcher. Ni una instalación fallida ni desinstalar deben borrar los mundos. Uso: python test_launcher.py"""
import json
import tempfile
import zipfile
from datetime import date, datetime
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
        win.bus.status.emit.assert_called_with("«Pack» desinstalada")


def test_status_texts():
    for text, shown in (("Descargando 3 mods…", ("Descargando 3 mods…", "")),
                        ("Mod 2 de 3 · sodium.jar", ("Descargando mods…", "2 de 3 · sodium.jar")),
                        ("Extract overrides/config/iris.properties]", ("Copiando archivos…", "iris.properties")),
                        ("Download client.jar", ("Descargando el juego…", "client.jar")),
                        ("Installing Minecraft 1.21", ("Instalando Minecraft…", "1.21")),
                        ("Installing Fabric 0.20 for Minecraft 1.21", ("Instalando Fabric…", "0.20")),
                        ("Install java runtime", ("Preparando Java…", "")),
                        ("Installation complete", ("", ""))):
        assert launcher.friendly_status(text) == shown


def test_last_played():
    night = datetime(2026, 12, 29, 23, 50).timestamp()
    for today, text in ((date(2026, 12, 29), "Jugaste hoy"), (date(2026, 12, 30), "Jugaste ayer"),
                        (date(2027, 1, 3), "Jugaste hace 5 días"), (date(2027, 3, 1), "Jugaste el 29/12/2026")):
        assert launcher.last_played_text(night, today) == text


def test_play_label():
    for installed, text in (({}, "Instalar"), ({"pack": {"version": "1"}}, "Actualizar"), ({"pack": {"version": "2"}}, "Jugar")):
        win = MagicMock(cfg={"installed": installed}, current="pack", installing=None, playing=False,
                        catalog={"pack": {"version": "2"}})
        win._needs_install = lambda iid: launcher.MainWindow._needs_install(win, iid)
        launcher.MainWindow._update_play_label(win)
        win.btn_play.setText.assert_called_once_with(text)


def test_update_removes_only_stale_files():
    def pack(path: Path, files: dict) -> dict:
        with zipfile.ZipFile(path, "w") as zf:
            zf.writestr("modrinth.index.json", json.dumps({"files": []}))
            for name, text in files.items():
                zf.writestr(f"overrides/{name}", text)
        return launcher.modpack_files(path)

    with tempfile.TemporaryDirectory() as d:
        game, outside = Path(d) / "pack", Path(d) / "fuera.txt"
        v1 = {"emotes/a.json": "a", "scripts/viejo.zs": "v", "scripts/editado.zs": "v", "config/sigue.txt": "1",
              "Config/Mayus.txt": "m", "saves/mapa/level.dat": "mapa", "options.txt": "o"}
        for name, text in (v1 | {"emotes/mio.json": "mio", "config/mio.txt": "a"}).items():
            (game / name).parent.mkdir(parents=True, exist_ok=True)
            (game / name).write_text(text)
        old = pack(Path(d) / "1.mrpack", v1)
        assert launcher.remove_stale_files(game, old) == 0             # sin lista anterior no se borra nada
        outside.write_text("a")
        (game / launcher.PACK_LIST).write_text(json.dumps(old | {"../fuera.txt": old["emotes/a.json"]}))
        (game / "scripts/editado.zs").write_text("cambiado por el jugador")

        new = pack(Path(d) / "2.mrpack", {"config/sigue.txt": "2", "config/mayus.txt": "m"})
        assert launcher.remove_stale_files(game, new) == 2             # emotes/a.json y scripts/viejo.zs
        left = {p.relative_to(game).as_posix().lower() for p in game.rglob("*") if p.is_file()}
        assert left == {"emotes/mio.json", "scripts/editado.zs", "config/sigue.txt", "config/mayus.txt", "config/mio.txt",
                        "saves/mapa/level.dat", "options.txt", launcher.PACK_LIST}
        assert outside.exists()
        (game / launcher.PACK_LIST).write_text("dañado")
        assert launcher.remove_stale_files(game, {}) == 0


if __name__ == "__main__":
    test_update_removes_only_stale_files()
    test_play_label()
    test_status_texts()
    test_last_played()
    test_uninstall_keeps_worlds()
    test_keeps_existing_worlds()
    test_cleans_new_folder()
    print("OK")
