"""Client for the Humanitarian Data Exchange (HDX) CKAN API.

HDX publishes most of Maguta's inputs (WFP prices, IPC, rainfall, OCHA boundaries) and its
CKAN catalogue API needs no key. Docs: https://data.humdata.org/api/3/action/help_show
"""

from __future__ import annotations

from datetime import datetime

import httpx
from pydantic import BaseModel, ConfigDict, Field

from maguta.ingest import http


class HdxError(RuntimeError):
    """HDX answered, but not with what was asked for."""


class HdxResource(BaseModel):
    """One downloadable file inside an HDX dataset."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    id: str
    name: str
    format: str
    url: str
    last_modified: datetime | None = None


class HdxDataset(BaseModel):
    """Catalogue metadata for an HDX dataset."""

    model_config = ConfigDict(extra="ignore", frozen=True, populate_by_name=True)

    name: str
    title: str
    licence: str | None = Field(default=None, alias="license_title")
    last_modified: datetime | None = None
    update_frequency_days: int | None = Field(default=None, alias="data_update_frequency")
    resources: tuple[HdxResource, ...] = ()

    def resource(self, name: str) -> HdxResource:
        """The resource called ``name`` (exact match)."""
        for res in self.resources:
            if res.name == name:
                return res
        available = ", ".join(r.name for r in self.resources)
        msg = f"dataset {self.name!r} has no resource {name!r}; available: {available}"
        raise HdxError(msg)


class HdxClient:
    """Thin, typed wrapper over the CKAN ``package_show`` action and resource downloads."""

    def __init__(self, client: httpx.Client, base_url: str) -> None:
        self._client = client
        self._api = base_url.rstrip("/") + "/api/3/action"

    def dataset(self, name: str) -> HdxDataset:
        """Fetch dataset metadata by its HDX name (slug)."""
        response = http.get(self._client, f"{self._api}/package_show", params={"id": name})
        body = response.json()
        if not body.get("success"):
            msg = f"package_show failed for {name!r}: {body.get('error')}"
            raise HdxError(msg)
        frequency = body["result"].get("data_update_frequency")
        result = {**body["result"], "data_update_frequency": _as_int(frequency)}
        return HdxDataset.model_validate(result)

    def download(self, resource: HdxResource) -> httpx.Response:
        """Download a resource's bytes."""
        return http.get(self._client, resource.url)


def _as_int(value: object) -> int | None:
    """HDX stores update frequency as a string of days; negative values mean 'never' or 'live'."""
    try:
        days = int(str(value))
    except (TypeError, ValueError):
        return None
    return days if days > 0 else None
