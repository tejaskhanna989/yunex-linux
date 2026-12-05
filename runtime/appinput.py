"""Bundle selection for the development engine. Unlike the small-app desktop profile, never materialize the main image merely to select an app."""

from pathlib import Path
import plistlib
from bundles import part, Bundle
from dmginput import DiskInput
from macho import need


class Application:
    read = Bundle.read
    nib = Bundle.nib
    iconpng = Bundle.iconpng
    close = Bundle.close

    def __init__(self, path, member=None, choose=None):
        self.path = Path(path).expanduser().absolute()
        self.disk = None
        self.member = None
        need(not self.path.is_symlink(), "Use the original bundle, not a symlink")
        try:
            if self.path.suffix.lower() in (".zip", ".dmg"):
                from zipinput import ZipInput

                self.disk = (
                    ZipInput if self.path.suffix.lower() == ".zip" else DiskInput
                )(self.path)
                apps = self.disk.apps
                if not member and len(apps) > 1 and choose:
                    member = choose(apps)
                need(
                    (member in apps) if member else len(apps) == 1,
                    "Select --member from the available applications: "
                    + ", ".join(apps[:8]),
                )
                self.member = member or apps[0]
            else:
                need(
                    self.path.is_dir()
                    and self.path.suffix.lower() == ".app"
                    and member is None,
                    "Select a .app directory or a supported .dmg or .zip",
                )
            self.info = plistlib.loads(self.read("Contents/Info.plist", 1 << 20))
            need(
                isinstance(self.info, dict)
                and self.info.get("CFBundlePackageType", "APPL") == "APPL",
                "Not a Mac application",
            )
            part(self.info.get("CFBundleExecutable"))
            self.name = (
                self.info.get("CFBundleDisplayName")
                or self.info.get("CFBundleName")
                or Path(self.member or self.path).stem
            )
            need(
                isinstance(self.name, str)
                and 0 < len(self.name) <= 256
                and self.name.isprintable(),
                "Invalid application title",
            )
        except BaseException:
            self.close()
            raise
