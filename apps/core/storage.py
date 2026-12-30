from django.core.files.base import ContentFile
from django.core.files.storage import Storage
from django.utils.encoding import filepath_to_uri


class DatabaseStorage(Storage):
    """Keeps uploaded files in the database, for hosts without a permanent disk.

    Public and private files are two separate areas. The view of one area can never
    open a file of the other.
    """

    def __init__(self, area="public", base_url="/media/"):
        self.area = area
        self.base_url = base_url

    def _rows(self, name=None):
        from .models import StoredFile

        rows = StoredFile.objects.filter(area=self.area)
        return rows if name is None else rows.filter(name=name)

    def _open(self, name, mode="rb"):
        data = self._rows(name).values_list("data", flat=True).first()
        if data is None:
            raise FileNotFoundError(name)
        return ContentFile(bytes(data), name=name)

    def _save(self, name, content):
        name = str(name).replace("\\", "/")
        content.seek(0)
        data = content.read()
        if isinstance(data, str):
            data = data.encode()
        self._rows().create(area=self.area, name=name, data=data, size=len(data))
        return name

    def delete(self, name):
        self._rows(name).delete()

    def exists(self, name):
        return self._rows(str(name).replace("\\", "/")).exists()

    def size(self, name):
        size = self._rows(name).values_list("size", flat=True).first()
        if size is None:
            raise FileNotFoundError(name)
        return size

    def url(self, name):
        return self.base_url + filepath_to_uri(name).lstrip("/")
