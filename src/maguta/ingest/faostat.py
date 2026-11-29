"""Client for FAOSTAT bulk downloads. Keyless; CC BY 4.0.

The FAOSTAT API needs a key (401 when verified on 2026-11-28), but every domain is also
published as a bulk zip, listed in a catalogue with its location, size and update date.
The zip URL is looked up in the catalogue on each fetch rather than hard coded, and the
downloaded zip is checked (CRC of every member, expected CSV present) before storing.
"""

from __future__ import annotations

import io
import zipfile
from datetime import datetime

import httpx
from pydantic import BaseModel, ConfigDict, Field

from maguta.ingest import http


class FaostatError(RuntimeError):
    """The catalogue or a bulk file is not what was expected."""


class FaostatDataset(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True, populate_by_name=True)

    code: str = Field(alias="DatasetCode")
    name: str = Field(alias="DatasetName")
    file_location: str = Field(alias="FileLocation")
    date_update: datetime = Field(alias="DateUpdate")


def normalized_member(archive: zipfile.ZipFile) -> str:
    """Name of the long format data file inside a FAOSTAT bulk zip."""
    names = [n for n in archive.namelist() if n.endswith("_All_Data_(Normalized).csv")]
    if len(names) != 1:
        msg = f"expected one normalized CSV in the zip, found {archive.namelist()}"
        raise FaostatError(msg)
    return names[0]


def verify_zip(content: bytes) -> None:
    """Raise unless ``content`` is an intact FAOSTAT bulk zip."""
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            bad = archive.testzip()
            if bad is not None:
                msg = f"corrupt member {bad!r} in FAOSTAT zip"
                raise FaostatError(msg)
            normalized_member(archive)
    except zipfile.BadZipFile as exc:
        msg = "FAOSTAT download is not a zip file"
        raise FaostatError(msg) from exc


class FaostatClient:
    def __init__(self, client: httpx.Client, catalogue_url: str) -> None:
        self._client = client
        self._catalogue_url = catalogue_url

    def dataset(self, code: str) -> FaostatDataset:
        catalogue = http.get(self._client, self._catalogue_url).json()
        for entry in catalogue["Datasets"]["Dataset"]:
            if entry.get("DatasetCode") == code:
                return FaostatDataset.model_validate(entry)
        msg = f"FAOSTAT dataset {code!r} is not in the bulk catalogue"
        raise FaostatError(msg)

    def download(self, dataset: FaostatDataset) -> bytes:
        content = http.get(self._client, dataset.file_location).content
        verify_zip(content)
        return content
