"""Resolve administrative names to OCHA P-codes, exactly or through documented aliases.

Matching is deliberately strict: names are compared after case folding and removing
punctuation and spaces, and any remaining difference must be listed in ``ALIASES`` with
the reason. Fuzzy matching is avoided because a wrong district silently corrupts figures.
"""

from __future__ import annotations

import re
from collections.abc import Mapping

import pandas as pd

# normalised source name -> normalised COD name, each with the reason it is needed.
ALIASES: Mapping[str, str] = {
    # COD-AB v01 merges Centenary and Muzarabani: Muzarabani district was formerly Centenary.
    "centenary": "centenarymuzarabani",
    "muzarabani": "centenarymuzarabani",
    # Malawi: IPC spells the district Chikhwawa, COD-AB Chikwawa (MW305).
    "chikhwawa": "chikwawa",
}

# FEWS NET district names -> COD-AB district names, scoped by province (raw names, as
# published). FEWS NET suffixes rural districts with "Rural" where COD-AB uses the bare name,
# and names towns "<X> Urban" where COD-AB uses the town name. Each target was checked
# against COD-AB v01: urban districts carry P-codes numbered 21 and above in their province.
# Verified 2026-11-29 against every livelihood zone FEWS NET classified from 2019 to Oct 2026.
FEWS_NET_ADMIN2: Mapping[tuple[str, str], str] = {
    ("Harare", "Harare Urban"): "Harare",
    ("Manicaland", "Chipinge Rural"): "Chipinge",
    ("Manicaland", "Mutare Rural"): "Mutare",
    ("Manicaland", "Rusape Urban"): "Rusape",
    ("Mashonaland Central", "Bindura Rural"): "Bindura",
    ("Mashonaland West", "Chegutu Rural"): "Chegutu",
    ("Mashonaland West", "Chinhoyi Urban"): "Chinhoyi",
    ("Mashonaland West", "Karoi Urban"): "Karoi",
    ("Masvingo", "Chiredzi Rural"): "Chiredzi",
    ("Masvingo", "Masvingo Rural"): "Masvingo",
    ("Matabeleland North", "Hwange Rural"): "Hwange",
    ("Matabeleland South", "Beitbridge Rural"): "Beitbridge",
    ("Matabeleland South", "Gwanda Rural"): "Gwanda",
    ("Midlands", "Gokwe South Rural"): "Gokwe South",
    ("Midlands", "Gweru Rural"): "Gweru",
    ("Midlands", "Kwekwe Rural"): "Kwekwe",
    ("Midlands", "Shurugwi Rural"): "Shurugwi",
    ("Midlands", "Shurugwi Urban"): "Shurugwi Town",
    ("Midlands", "Zvishavane Rural"): "Zvishavane",
}

_NON_ALNUM = re.compile(r"[^0-9a-z]")
# "Central Region" or "Midlands Province" name the admin 1 unit "Central" or "Midlands".
_ADMIN1_SUFFIX = re.compile(r"(?:region|province)$")
# Values sources write where the unit is unknown (WFP markets); they mean missing.
PLACEHOLDERS = frozenset({"administrativeunitnotavailable", "notavailable", "unknown"})


def _placeholder(name: object) -> bool:
    return isinstance(name, str) and normalise(name) in PLACEHOLDERS


class UnresolvedNameError(LookupError):
    """One or more administrative names could not be matched to a P-code."""


def normalise(name: str) -> str:
    """Case fold and strip everything except letters and digits."""
    return _NON_ALNUM.sub("", name.casefold())


def _key(name: str) -> str:
    key = normalise(name)
    return ALIASES.get(key, key)


class Gazetteer:
    """Lookup of admin 1 and admin 2 P-codes by name."""

    def __init__(
        self,
        admin1: pd.DataFrame,
        admin2: pd.DataFrame,
        admin2_aliases: Mapping[tuple[str, str], str] | None = None,
    ) -> None:
        """``admin1``: columns pcode, name. ``admin2``: columns pcode, name, admin1_pcode.

        ``admin2_aliases`` maps a source's (province, district) names to the COD-AB district
        name in that province, for one source's naming convention (see ``FEWS_NET_ADMIN2``).
        """
        self._admin2_aliases: dict[tuple[str, str], str] = {
            (_key(a1), _key(a2)): _key(target)
            for (a1, a2), target in (admin2_aliases or {}).items()
        }
        self._admin1: dict[str, str] = {
            _key(str(n)): str(p) for n, p in zip(admin1["name"], admin1["pcode"], strict=True)
        }
        names1 = {str(p): str(n) for p, n in zip(admin1["pcode"], admin1["name"], strict=True)}
        self._admin2: dict[tuple[str, str], str] = {
            (_key(names1[str(parent)]), _key(str(name))): str(pcode)
            for name, pcode, parent in zip(
                admin2["name"], admin2["pcode"], admin2["admin1_pcode"], strict=True
            )
        }
        self._admin2_by_name: dict[str, list[tuple[str, str]]] = {}
        for name, pcode, parent in zip(
            admin2["name"], admin2["pcode"], admin2["admin1_pcode"], strict=True
        ):
            self._admin2_by_name.setdefault(_key(str(name)), []).append((str(parent), str(pcode)))

    def admin1(self, name: str) -> str:
        """P-code of a province (or region: "Central Region" finds "Central")."""
        key = _key(name)
        for candidate in (key, _ADMIN1_SUFFIX.sub("", key)):
            if candidate in self._admin1:
                return self._admin1[candidate]
        msg = f"unknown admin 1 name {name!r}"
        raise UnresolvedNameError(msg)

    def admin2_only(self, admin2_name: str) -> tuple[str, str]:
        """(admin 1, admin 2) P-codes of a district named without its province.

        For sources that give the district alone (Malawi's IPC areas); a name that two
        provinces share cannot be resolved this way and raises.
        """
        found = self._admin2_by_name.get(_key(admin2_name), [])
        if len(found) != 1:
            why = "unknown" if not found else "ambiguous"
            msg = f"{why} admin 2 name {admin2_name!r} without a province"
            raise UnresolvedNameError(msg)
        return found[0]

    def admin2(self, admin1_name: str, admin2_name: str) -> str:
        """P-code of a district, disambiguated by its province."""
        province = _key(admin1_name)
        if province not in self._admin1:  # "Southern Region" → "southern"
            province = _ADMIN1_SUFFIX.sub("", province)
        key = (province, _key(admin2_name))
        key = (key[0], self._admin2_aliases.get(key, key[1]))
        try:
            return self._admin2[key]
        except KeyError:
            msg = f"unknown admin 2 name {admin2_name!r} in {admin1_name!r}"
            raise UnresolvedNameError(msg) from None

    def resolve(
        self, admin1_names: pd.Series, admin2_names: pd.Series
    ) -> tuple[pd.Series, pd.Series]:
        """Vectorised resolution. Missing names stay missing; unknown names raise, all listed."""
        unresolved: set[str] = set()
        p1: list[str | None] = []
        p2: list[str | None] = []
        for raw1, raw2 in zip(admin1_names, admin2_names, strict=True):
            a1 = None if _placeholder(raw1) else raw1
            a2 = None if _placeholder(raw2) else raw2
            code1 = code2 = None
            try:
                if isinstance(a1, str):
                    code1 = self.admin1(a1)
                    if isinstance(a2, str):
                        code2 = self.admin2(a1, a2)
                elif isinstance(a2, str):
                    code1, code2 = self.admin2_only(a2)
            except UnresolvedNameError as exc:
                unresolved.add(str(exc))
            p1.append(code1)
            p2.append(code2)
        if unresolved:
            raise UnresolvedNameError("; ".join(sorted(unresolved)))
        index = admin1_names.index
        return pd.Series(p1, index=index, dtype="object"), pd.Series(
            p2, index=index, dtype="object"
        )


# FEWS NET's district naming quirks, per country (ISO alpha 3).
FEWS_NET_ADMIN2_BY_COUNTRY: Mapping[str, Mapping[tuple[str, str], str]] = {
    "ZWE": FEWS_NET_ADMIN2,
}
