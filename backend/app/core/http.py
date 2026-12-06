from typing import Never

from fastapi import HTTPException


def fail(status: int, code: str, message: str, **details: object) -> Never:
    raise HTTPException(status, {"code": code, "message": message, **details})


def data(value):
    return {"data": value}


def page(items, total: int, offset: int, limit: int):
    return data({"items": items, "total": total, "offset": offset, "limit": limit})
