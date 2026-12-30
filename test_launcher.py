"""Comprobaciones rápidas del launcher. Ni una instalación fallida ni desinstalar deben borrar los mundos. Uso: python test_launcher.py"""
import json
import os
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


def test_playtime():
    for seconds, text in ((59, ""), (60, "1 min de juego"), (3599, "59 min de juego"), (45296, "12 h 34 min de juego")):
        assert launcher.playtime_text(seconds) == text

    with tempfile.TemporaryDirectory() as d, patch.object(launcher, "INSTANCES_DIR", Path(d)):
        cfg = {"playtime": {"pack": 100}, "last_played": {"pack": 1000, "otra": 5}, "open_session": "pack"}
        assert launcher.played_seconds(cfg, "pack") == 100             # sin registro de Minecraft no se inventa nada
        log = Path(d) / "pack" / "logs" / "latest.log"
        log.parent.mkdir(parents=True)
        log.write_text("Stopping!")
        os.utime(log, (1600, 1600))                                    # el launcher se cerró; Minecraft siguió hasta 1600
        assert launcher.played_seconds(cfg, "pack") == 700
        assert launcher.played_seconds(cfg, "otra") == 0
        launcher.close_session(cfg)
        launcher.close_session(cfg)                                    # la misma partida no se suma dos veces
        assert (cfg["playtime"], cfg["open_session"]) == ({"pack": 700}, None)
        cfg["open_session"] = "pack"
        launcher.close_session(cfg, 900)                               # reloj del PC atrasado: nunca resta
        assert cfg["playtime"] == {"pack": 700}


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


def test_update_backs_up_worlds():
    with tempfile.TemporaryDirectory() as d:
        game = Path(d) / "instances" / "pack"
        level = game / "saves" / "mundo" / "level.dat"
        level.parent.mkdir(parents=True)
        (game / "mods").mkdir()
        (game / "mods" / "a.jar").write_text("v1")
        level.write_text("mundo")
        win = MagicMock(cfg={"installed": {}})
        entry = {"id": "pack", "name": "Pack", "version": "2", "mrpack_url": "https://x/p.mrpack"}
        with (patch.multiple(launcher, INSTANCES_DIR=Path(d) / "instances", MC_DIR=Path(d) / "mc", DOWNLOADS_DIR=Path(d) / "dl"),
              patch.object(launcher, "download_file"), patch.object(launcher, "fetch_mods", side_effect=OSError) as mods):
            try:
                launcher.MainWindow._install(win, entry)
            except OSError:
                pass
            copies = list((game / launcher.WORLD_COPIES).glob("*/mundo/level.dat"))
            assert [c.read_text() for c in copies] == ["mundo"]
            # Si la copia no se puede hacer, la actualización se para sin tocar nada
            mods.reset_mock()
            with patch.object(launcher.shutil, "copytree", side_effect=launcher.shutil.Error([])):
                try:
                    launcher.MainWindow._install(win, entry)
                    raise AssertionError("debía parar")
                except RuntimeError as e:
                    assert "mundos" in str(e)
            mods.assert_not_called()
        assert (game / "mods" / "a.jar").read_text() == "v1" and level.read_text() == "mundo"


def test_keeps_last_three_copies():
    with tempfile.TemporaryDirectory() as d:
        game = Path(d)
        launcher.backup_worlds(game)                                   # sin mundos no hace nada
        (game / "saves").mkdir()
        launcher.backup_worlds(game)
        assert not (game / launcher.WORLD_COPIES).exists()
        (game / "saves" / "mundo").mkdir()
        for day in range(1, 6):
            with patch.object(launcher.time, "strftime", return_value=f"2026-12-0{day} 10.00.00"):
                launcher.backup_worlds(game)
        assert [p.name[:10] for p in sorted((game / launcher.WORLD_COPIES).iterdir())] == ["2026-12-03", "2026-12-04", "2026-12-05"]


if __name__ == "__main__":
    test_update_backs_up_worlds()
    test_keeps_last_three_copies()
    test_update_removes_only_stale_files()
    test_play_label()
    test_status_texts()
    test_last_played()
    test_playtime()
    test_uninstall_keeps_worlds()
    test_keeps_existing_worlds()
    test_cleans_new_folder()
    print("OK")
