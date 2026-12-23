"""Run as root by the linux-install job (.github/workflows/ci.yml), on a machine with the service installed and stopped. An
update that's undone at night has root ask for the database back. What's in the data folder is the service's account's to
arrange, so that account does it: a link there leads nowhere it couldn't go by itself, and what's put back is its own."""

import os
import pwd
import sys
import time
from pathlib import Path

from app.core import config, db
from app.services import updates


def main(folder: Path) -> None:
    """``folder``: one that only root can look into."""
    service = pwd.getpwnam("syntropy")
    data, path = config.data_dir(), config.db_path()
    before = path.read_bytes()
    private, new = folder / "only-root-reads-this", folder / "only-root-could-make-this"
    private.write_text("private")
    private.chmod(0o600)
    copies = data / db.PRE_UPGRADE_DIR
    copies.mkdir(exist_ok=True)
    copy = copies / f"syntropy-v1-{time.strftime('%Y%m%d-%H%M%S', time.gmtime())}.db"
    restoring = path.with_name(f"{path.name}.restoring")

    def refused(what: str) -> None:
        try:
            db.restore_pre_upgrade(time.time() - 60)
        except OSError as exc:
            print(f"{what}: refused ({exc})")
        else:
            sys.exit(f"{what}: root followed it")
        assert path.read_bytes() == before, "the database changed"

    copy.symlink_to(private)
    refused("a link to a file that only root reads")
    copy.unlink()
    copy.write_bytes(before)
    for made in (copies, copy):
        os.chown(made, service.pw_uid, service.pw_gid)
    restoring.symlink_to(new)
    refused("a link to where only root writes")
    assert not new.exists()

    assert db.restore_pre_upgrade(time.time() - 60) == copy
    assert path.stat().st_uid == service.pw_uid, "the service can't use what was put back"
    assert path.read_bytes() == before

    note = data / "update-failed.json"
    note.unlink(missing_ok=True)
    note.symlink_to(private)
    updates.note_failed_update("99.0.0", "a try")
    assert private.read_text() == "private" and not note.is_symlink() and note.stat().st_uid == service.pw_uid
    updates.clear_failed_update()
    copy.unlink()
    print("The database was put back by the service's account, and nothing was followed out of its folder.")


if __name__ == "__main__":
    main(Path("/root"))
