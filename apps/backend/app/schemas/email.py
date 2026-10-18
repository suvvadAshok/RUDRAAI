from pydantic import BaseModel, Field


class EmailItem(BaseModel):
    id: str = Field(..., description="Message sequence ID or UID.")
    subject: str = Field(..., description="Email subject.")
    sender: str = Field(..., description="From sender header.")
    date: str = Field(..., description="Email received date/time.")
    snippet: str = Field("", description="First 160 characters preview.")
    is_unread: bool = Field(True, description="Whether message is unread.")


class EmailInboxStatus(BaseModel):
    configured: bool
    email_address: str | None = None
    unread_count: int = 0
    status_message: str


class EmailSummaryResponse(BaseModel):
    status: str = "success"
    configured: bool
    unread_count: int
    emails: list[EmailItem] = []
    executive_summary: str
    spoken_summary: str
