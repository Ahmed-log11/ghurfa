"""
catalog.py

Owner: Person 3 (Products)
Purpose: Load and validate the product catalog (data/catalog/products.csv).
Every size and price the app shows comes from here, never from an LLM.

Which file is read:
- default: data/catalog/products.csv
- env var GHURFA_CATALOG=<path> overrides the default
- use_catalog(path) overrides both (tests use it for mock_products.csv)

A broken row raises CatalogError with the file name, line number and product id.
"""

from __future__ import annotations

import csv
import os
from pathlib import Path
from typing import get_args

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from backend.schemas.room import PRODUCT_ID_PATTERN, Category, RoomType, StyleTag

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CATALOG = REPO_ROOT / "data" / "catalog" / "products.csv"
MOCK_CATALOG = REPO_ROOT / "data" / "catalog" / "mock_products.csv"
ENV_VAR = "GHURFA_CATALOG"

COLUMNS = (
    "product_id", "name", "category", "store", "width_cm", "depth_cm", "height_cm",
    "price_sar", "url", "image_file", "style_tags", "added_by", "verified", "notes",
    "room_type", "seats", "image_url",
)
ROOM_TYPES = (*get_args(RoomType), "both")
STYLE_TAGS = frozenset(get_args(StyleTag))
CATEGORIES = frozenset(get_args(Category))

_TRUE = {"true", "1", "yes", "✓", "✔"}
_FALSE = {"false", "0", "no", ""}


class CatalogError(ValueError):
    """The catalog file is missing, has the wrong columns, or has a broken row."""


class Product(BaseModel):
    """One catalog row. Frozen: nothing downstream can change a size or a price."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    product_id: str = Field(pattern=PRODUCT_ID_PATTERN)
    name: str = Field(min_length=1)
    category: Category
    store: str = Field(min_length=1)
    width_cm: float = Field(gt=0)
    depth_cm: float = Field(gt=0)
    height_cm: float = Field(gt=0)
    price_sar: float = Field(gt=0)
    url: str = Field(min_length=1)
    image_file: str = Field(min_length=1)
    style_tags: tuple[StyleTag, ...] = Field(min_length=1)
    added_by: str = Field(min_length=1)
    verified: bool
    notes: str = ""
    room_type: str
    seats: int | None = Field(default=None, gt=0)
    image_url: str = ""  # empty in the mock rows

    @field_validator("style_tags", mode="before")
    @classmethod
    def _split_tags(cls, v):
        if isinstance(v, str):
            return tuple(t.strip() for t in v.split(";") if t.strip())
        return v

    @field_validator("verified", mode="before")
    @classmethod
    def _parse_bool(cls, v):
        if isinstance(v, str):
            s = v.strip().lower()
            if s in _TRUE:
                return True
            if s in _FALSE:
                return False
            raise ValueError(f"verified must be TRUE or FALSE, got {v!r}")
        return v

    @field_validator("seats", mode="before")
    @classmethod
    def _empty_seats(cls, v):
        return None if isinstance(v, str) and not v.strip() else v

    @field_validator("room_type")
    @classmethod
    def _room_type(cls, v: str) -> str:
        if v not in ROOM_TYPES:
            raise ValueError(f"room_type must be one of {ROOM_TYPES}, got {v!r}")
        return v

    def suits_room(self, room_type: str) -> bool:
        return self.room_type in (room_type, "both")


class Catalog:
    """All products of one file, by id. Read-only."""

    def __init__(self, products: list[Product], source: Path) -> None:
        self.source = source
        self._by_id = {p.product_id: p for p in products}

    def __len__(self) -> int:
        return len(self._by_id)

    def __contains__(self, product_id: object) -> bool:
        return product_id in self._by_id

    def __iter__(self):
        return iter(self._by_id.values())

    def get(self, product_id: str) -> Product:
        try:
            return self._by_id[product_id]
        except KeyError:
            raise KeyError(f"no product {product_id!r} in {self.source.name}") from None

    def by_category(self, category: str) -> list[Product]:
        return [p for p in self._by_id.values() if p.category == category]


def load_catalog_file(path: str | Path) -> Catalog:
    """Read and validate a catalog CSV. Raises CatalogError naming the broken line."""
    path = Path(path)
    if not path.is_file():
        raise CatalogError(f"catalog file not found: {path}")
    products: list[Product] = []
    seen: dict[str, int] = {}
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        header = tuple(h.strip() for h in (reader.fieldnames or ()))
        if header != COLUMNS:
            missing = [c for c in COLUMNS if c not in header]
            extra = [c for c in header if c not in COLUMNS]
            raise CatalogError(
                f"{path.name} line 1: header must be the 17 catalog columns in order"
                f" (missing {missing}, unexpected {extra})"
            )
        for row in reader:
            line = reader.line_num
            if None in row:  # more cells than columns
                raise CatalogError(f"{path.name} line {line}: too many cells")
            values = {k.strip(): (v or "").strip() for k, v in row.items()}
            if not any(values.values()):
                continue  # blank line
            pid = values.get("product_id") or "?"
            try:
                product = Product.model_validate(values)
            except ValidationError as e:
                problems = "; ".join(
                    f"{'.'.join(map(str, err['loc'])) or 'row'}: {err['msg']}" for err in e.errors()
                )
                raise CatalogError(f"{path.name} line {line} ({pid}): {problems}") from None
            if pid in seen:
                raise CatalogError(
                    f"{path.name} line {line} ({pid}): duplicate product_id, first on line {seen[pid]}"
                )
            seen[pid] = line
            products.append(product)
    return Catalog(products, path)


# ---------------------------------------------------------------------------
# Which catalog the app uses
# ---------------------------------------------------------------------------

_override: Path | None = None
_cache: dict[tuple[str, float], Catalog] = {}


def use_catalog(path: str | Path | None) -> None:
    """Point the app at another catalog file (tests: MOCK_CATALOG). None goes back to default."""
    global _override
    _override = Path(path) if path is not None else None


def catalog_path() -> Path:
    if _override is not None:
        return _override
    env = os.environ.get(ENV_VAR)
    return Path(env) if env else DEFAULT_CATALOG


def get_catalog() -> Catalog:
    """The current catalog, cached until the file changes on disk."""
    path = catalog_path()
    try:
        mtime = path.stat().st_mtime
    except FileNotFoundError:
        raise CatalogError(f"catalog file not found: {path}") from None
    key = (str(path.resolve()), mtime)
    if key not in _cache:
        _cache.clear()
        _cache[key] = load_catalog_file(path)
    return _cache[key]
