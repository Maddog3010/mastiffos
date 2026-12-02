import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from basalt import config  # noqa: E402
from basalt.files import MARKER  # noqa: E402

PASSWORD = "geheim-und-lang"


def sandbox(test):
    """Leerer Datenordner samt Konfiguration, wird nach dem Test gelöscht."""
    tmp = tempfile.TemporaryDirectory()
    test.addCleanup(tmp.cleanup)
    base = tmp.name
    cfg = dict(config.DEFAULTS, data_dir=os.path.join(base, "daten"), state_dir=os.path.join(base, "state"),
               status_dir=os.path.join(base, "status"), smb_conf=os.path.join(base, "smb.conf"),
               bind="127.0.0.1", port=0, key_file=os.path.join(base, "update.pub"),
               app_dir=os.path.join(base, "app"), run_dir=os.path.join(base, "run"), recycle_modules=[],
               tls_dir=os.path.join(base, "tls"), https_port=8443, sftp_dir=os.path.join(base, "sftp"), wg_dir=os.path.join(base, "wg"), tun_path=os.path.join(base, "tun"), container_file=os.path.join(base, "container"),
               sshd=os.path.join(base, "kein-sshd"), nfs_datei=os.path.join(base, "exports", "mastiffos.exports"),
               exportfs=os.path.join(base, "kein-exportfs"))
    for key in ("data_dir", "state_dir", "status_dir", "run_dir"):
        os.makedirs(cfg[key])
    open(os.path.join(cfg["data_dir"], MARKER), "w").close()
    with open(os.path.join(base, "basalt.conf"), "w") as handle:
        json.dump(cfg, handle)
    return base, cfg
