from pydantic import BaseModel


class ErrorResponse(BaseModel):
    detail: str
    code: str


class ChatTurn(BaseModel):
    role: str
    content: str