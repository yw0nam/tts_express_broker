"""Shared Pydantic validators for MCP tool parameters.

일부 LLM 클라이언트가 JSON null 대신 문자열 'None' / 'null' / '' 을 optional
파라미터로 전달하면서 Pydantic 검증이 실패하는 케이스가 있어, 이를 Python None
으로 강제 변환하는 BeforeValidator를 제공합니다.

Usage:
    from core.mcp_validators import NullableBool, NullableStr

    def tool(ctx: Context, is_read: NullableBool = None, ...): ...
"""

from typing import Annotated, Any

from pydantic import BeforeValidator


_NONE_STRINGS = {"none", "null", ""}


def _coerce_none_string(v: Any) -> Any:
    """문자열 'None' / 'null' / '' 을 Python None으로 변환합니다."""
    if isinstance(v, str) and v.strip().lower() in _NONE_STRINGS:
        return None
    return v


NullableBool = Annotated[bool | None, BeforeValidator(_coerce_none_string)]
NullableStr = Annotated[str | None, BeforeValidator(_coerce_none_string)]
NullableInt = Annotated[int | None, BeforeValidator(_coerce_none_string)]
NullableList = Annotated[list[Any] | None, BeforeValidator(_coerce_none_string)]
NullableAttendees = Annotated[
    list[dict[str, Any]] | str | None, BeforeValidator(_coerce_none_string)
]
