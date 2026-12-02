"""Wer darf was. Jede Anfrage eines normalen Benutzers läuft durch diese Klasse."""
from .files import FileError
from .users import ADMIN, Users


class Access:
    def __init__(self, user, shares):
        self.name = user["name"]
        self.admin = user["rolle"] == ADMIN
        self.must_change = user.get("aendern") is True
        self.groups = list(user.get("gruppen") or [])
        self.shares = shares                   # Liste aus Shares.load()

    def share_level(self, name):
        """"schreiben", "lesen" oder None für eine Freigabe."""
        if self.admin:
            return "schreiben"
        for share in self.shares:
            if share["name"] == name:
                right = Users.effective(share["rechte"], {"name": self.name, "gruppen": self.groups})
                if not share["aktiv"] or not right:
                    return None
                return "lesen" if share["nur_lesen"] else right
        return None

    def visible(self):
        """[(Freigabe, Recht)] für diesen Benutzer."""
        pairs = ((s["name"], self.share_level(s["name"])) for s in self.shares)
        return [(name, level) for name, level in pairs if level]

    def level(self, rel):
        parts = [p for p in rel.split("/") if p]
        if self.admin:
            return "schreiben"
        return self.share_level(parts[0]) if parts else None

    def require(self, rel, write=False, inside=False):
        """inside: nicht der Hauptordner einer Freigabe selbst."""
        if self.admin:
            return
        level = self.level(rel)
        if not level:
            raise FileError("Nicht gefunden.", 404)       # verrät nicht, ob es den Ordner gibt
        if write and level != "schreiben":
            raise FileError("Du darfst hier nur lesen.", 403)
        if inside and len([p for p in rel.split("/") if p]) < 2:
            raise FileError("Das darf nur ein Administrator.", 403)

    def allows(self, rel, write=False, inside=False):
        try:
            self.require(rel, write, inside)
        except FileError:
            return False
        return True
