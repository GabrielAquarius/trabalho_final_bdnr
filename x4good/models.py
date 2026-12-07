"""Modelos de entrada da API (validação com Pydantic)."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, EmailStr, Field

ProfileVisibility = Literal["public", "friends", "private"]
PostVisibility = Literal["public", "followers", "friends", "private"]
CommunityVisibility = Literal["public", "private"]
Reaction = Literal["like", "love", "haha", "wow", "sad", "angry", "support"]


class UserCreate(BaseModel):
    username: str = Field(min_length=3, max_length=30, pattern=r"^[A-Za-z0-9_.]+$")
    name: str = Field(min_length=1, max_length=100)
    email: EmailStr
    bio: str | None = Field(default=None, max_length=500)
    avatar_url: str | None = None
    birth_date: date | None = None
    language: str = "pt-BR"
    visibility: ProfileVisibility = "public"
    interests: list[str] = []
    location_id: str | None = None


class ProfileUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    bio: str | None = Field(default=None, max_length=500)
    avatar_url: str | None = None
    birth_date: date | None = None
    language: str | None = None
    visibility: ProfileVisibility | None = None


class InterestsUpdate(BaseModel):
    add: list[str] = []
    remove: list[str] = []


class FollowOptions(BaseModel):
    notifications: bool = True


class BlockOptions(BaseModel):
    reason: str | None = None


class MuteOptions(BaseModel):
    days: int | None = Field(default=None, ge=1, le=3650)


class DeviceCreate(BaseModel):
    type: Literal["mobile", "desktop", "tablet", "vr_headset", "wearable", "other"]
    os: str | None = None
    model: str | None = None


class LocationRef(BaseModel):
    location_id: str


class MediaItem(BaseModel):
    type: Literal["image", "video", "audio", "gif", "3d"]
    url: str
    alt_text: str | None = None


class PostCreate(BaseModel):
    text: str = Field(min_length=1, max_length=5000)
    visibility: PostVisibility = "public"
    language: str = "pt-BR"
    topics: list[str] = []
    hashtags: list[str] = []
    media: list[MediaItem] = []
    tagged_user_ids: list[str] = []
    community_id: str | None = None
    location_id: str | None = None
    device_id: str | None = None


class PostUpdate(BaseModel):
    text: str | None = Field(default=None, min_length=1, max_length=5000)
    visibility: PostVisibility | None = None


class PostTagging(BaseModel):
    topics: list[str] = []
    hashtags: list[str] = []
    tagged_user_ids: list[str] = []


class LikeCreate(BaseModel):
    reaction: Reaction = "like"
    device_id: str | None = None


class CommentCreate(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    parent_id: str | None = None


class ShareCreate(BaseModel):
    comment: str | None = Field(default=None, max_length=500)
    visibility: PostVisibility = "public"


class ViewCreate(BaseModel):
    duration_seconds: float = Field(default=0, ge=0)
    device_id: str | None = None
    source: Literal["feed", "profile", "search", "recommendation", "share", "community"] = "feed"


class CommunityCreate(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    description: str | None = Field(default=None, max_length=1000)
    visibility: CommunityVisibility = "public"
    topics: list[str] = []


class MemberAdd(BaseModel):
    user_id: str
    role: Literal["member", "admin"] = "member"


class EventCreate(BaseModel):
    title: str = Field(min_length=2, max_length=150)
    description: str | None = None
    mode: Literal["online", "virtual"] = "online"
    url: str | None = None
    starts_at: datetime
    ends_at: datetime | None = None
    community_id: str | None = None
    topics: list[str] = []


class AttendCreate(BaseModel):
    status: Literal["going", "interested"] = "going"


class LocationCreate(BaseModel):
    name: str
    city: str | None = None
    country: str | None = None
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)


class AdCreate(BaseModel):
    advertiser: str
    title: str
    text: str
    url: str | None = None
    budget: float = Field(default=0.0, ge=0)
    topics: list[str] = []
    location_ids: list[str] = []


class AdView(BaseModel):
    clicked: bool = False


class GenericNode(BaseModel):
    properties: dict[str, Any] = {}


class GenericRelationship(BaseModel):
    from_label: str
    from_id: str
    type: str
    to_label: str
    to_id: str
    properties: dict[str, Any] = {}
