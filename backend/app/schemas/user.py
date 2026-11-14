from pydantic import BaseModel, Field, field_validator
import re


class UserRegistration(BaseModel):
    discord_id: str = Field(min_length=17, max_length=20)
    kick_username: str = Field(min_length=1, max_length=100)
    rainbet_username: str = Field(min_length=1, max_length=100)

    @field_validator("discord_id")
    @classmethod
    def validate_discord_id(cls, value):
        if not value.isdigit():
            raise ValueError("Discord ID must contain only numbers.")
        return value

    @field_validator("kick_username", "rainbet_username")
    @classmethod
    def clean_usernames(cls, value):
        value = value.strip()

        if not value:
            raise ValueError("Username cannot be empty.")

        return value