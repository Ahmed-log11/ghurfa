"""
test_registry.py

Owner: Ahmed
Purpose: Tool declaration, input/output validation, and the LangChain bridge.
Uses a fresh ToolRegistry per test so the app-wide registry is untouched.
"""

import json

import pytest
from pydantic import BaseModel, Field

from backend.tools.registry import Tool, ToolInputError, ToolOutputError, ToolRegistry


class PriceIn(BaseModel):
    product_id: str = Field(pattern=r"^p_\d{4}$")


class PriceOut(BaseModel):
    product_id: str
    price_sar: float = Field(gt=0)


CATALOG = {"p_0142": 4900.0}


@pytest.fixture
def reg():
    r = ToolRegistry()

    @r.tool(name="get_price", description="Catalog price of a product, in SAR.",
            input=PriceIn, output=PriceOut)
    def get_price(args: PriceIn) -> PriceOut:
        return PriceOut(product_id=args.product_id, price_sar=CATALOG[args.product_id])

    @r.tool(name="broken_price", description="Returns a bad price (for the test).",
            input=PriceIn, output=PriceOut)
    def broken_price(args: PriceIn) -> dict:
        return {"product_id": args.product_id, "price_sar": -1}

    return r


def test_declare_and_call(reg):
    assert reg.names() == ["broken_price", "get_price"]
    out = reg.call("get_price", {"product_id": "p_0142"})
    assert isinstance(out, PriceOut) and out.price_sar == 4900


def test_bad_input_is_rejected_before_the_function_runs(reg):
    with pytest.raises(ToolInputError):
        reg.call("get_price", {"product_id": "sofa"})


def test_bad_output_raises(reg):
    with pytest.raises(ToolOutputError):
        reg.call("broken_price", {"product_id": "p_0142"})


def test_declaration_rules(reg):
    with pytest.raises(ValueError):  # duplicate name
        reg.register(Tool("get_price", "dup", PriceIn, PriceOut, lambda a: a))
    with pytest.raises(ValueError):  # not snake_case
        Tool("GetPrice", "x", PriceIn, PriceOut, lambda a: a)
    with pytest.raises(ValueError):  # empty description
        Tool("get_x", "  ", PriceIn, PriceOut, lambda a: a)
    with pytest.raises(TypeError):   # schema must be a Pydantic model
        Tool("get_x", "x", dict, PriceOut, lambda a: a)
    with pytest.raises(KeyError):
        reg.get("nope")


def test_select_gives_only_the_named_tools(reg):
    assert [t.name for t in reg.select(["get_price"])] == ["get_price"]


def test_langchain_bridge(reg):
    pytest.importorskip("langchain_core")
    (lc,) = reg.as_langchain(["get_price"])
    assert lc.name == "get_price"
    assert "product_id" in lc.args
    assert json.loads(lc.invoke({"product_id": "p_0142"})) == {"product_id": "p_0142", "price_sar": 4900.0}
    # A bad LLM call comes back as text, so the agent can retry instead of crashing.
    msg = lc.invoke({"product_id": "sofa"})
    assert isinstance(msg, str) and "invalid" in msg.lower()
