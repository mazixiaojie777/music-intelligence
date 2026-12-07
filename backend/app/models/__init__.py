from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    false,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def now() -> datetime:
    return datetime.now(UTC)


def new_id() -> str:
    return str(uuid4())


class Base(DeclarativeBase):
    pass


class Entity:
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Owned(Entity):
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)


class User(Entity, Base):
    __tablename__ = "users"
    email: Mapped[str] = mapped_column(String(320), unique=True)
    password_hash: Mapped[str] = mapped_column(Text)
    name: Mapped[str] = mapped_column(String(100))
    theme: Mapped[str] = mapped_column(String(10), default="dark")
    ai_consent: Mapped[bool] = mapped_column(Boolean, default=False)
    avatar: Mapped[str | None] = mapped_column(String(20))


class UserSession(Owned, Base):
    __tablename__ = "user_sessions"
    refresh_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class Track(Owned, Base):
    __tablename__ = "tracks"
    __table_args__ = (
        UniqueConstraint("user_id", "source", "fingerprint"),
        Index("ix_tracks_owner_artist", "user_id", "artist_key"),
    )
    source: Mapped[str] = mapped_column(String(24))
    fingerprint: Mapped[str] = mapped_column(String(64))
    title: Mapped[str] = mapped_column(String(250))
    title_key: Mapped[str] = mapped_column(String(250))
    artist: Mapped[str] = mapped_column(String(250))
    artist_key: Mapped[str] = mapped_column(String(250))
    album: Mapped[str | None] = mapped_column(String(250))
    version: Mapped[str] = mapped_column(String(120))
    isrc: Mapped[str | None] = mapped_column(String(12), index=True)
    mbid: Mapped[str | None] = mapped_column(String(36), index=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    release_date: Mapped[str | None] = mapped_column(String(10))
    language: Mapped[str | None] = mapped_column(String(50))
    tags: Mapped[list] = mapped_column(JSON)
    genres: Mapped[list] = mapped_column(JSON)
    genre_lookup: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    external_ai_permission: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    official_url: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)


class ExternalIdentifier(Owned, Base):
    __tablename__ = "external_identifiers"
    __table_args__ = (UniqueConstraint("user_id", "source", "namespace", "value"),)
    source: Mapped[str] = mapped_column(String(24))
    namespace: Mapped[str] = mapped_column(String(24))
    value: Mapped[str] = mapped_column(String(160))
    track_id: Mapped[str] = mapped_column(ForeignKey("tracks.id", ondelete="CASCADE"), index=True)


class Favorite(Owned, Base):
    __tablename__ = "user_favorites"
    __table_args__ = (UniqueConstraint("user_id", "track_id"),)
    track_id: Mapped[str] = mapped_column(ForeignKey("tracks.id", ondelete="CASCADE"), index=True)


class Listen(Owned, Base):
    __tablename__ = "user_listens"
    __table_args__ = (UniqueConstraint("user_id", "track_id", "played_at"),)
    track_id: Mapped[str] = mapped_column(ForeignKey("tracks.id", ondelete="CASCADE"), index=True)
    played_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class Playlist(Owned, Base):
    __tablename__ = "playlists"
    name: Mapped[str] = mapped_column(String(180))
    category: Mapped[str] = mapped_column(String(80), default="")
    description: Mapped[str] = mapped_column(Text, default="")
    source: Mapped[str] = mapped_column(String(24), default="local")
    source_url: Mapped[str | None] = mapped_column(Text)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PlaylistTrack(Owned, Base):
    __tablename__ = "playlist_tracks"
    __table_args__ = (UniqueConstraint("playlist_id", "position"),)
    playlist_id: Mapped[str] = mapped_column(ForeignKey("playlists.id", ondelete="CASCADE"))
    track_id: Mapped[str] = mapped_column(ForeignKey("tracks.id", ondelete="CASCADE"))
    position: Mapped[int] = mapped_column(Integer)


class Snapshot(Owned, Base):
    __tablename__ = "playlist_snapshots"
    __table_args__ = (UniqueConstraint("playlist_id", "sequence"),)
    playlist_id: Mapped[str] = mapped_column(ForeignKey("playlists.id", ondelete="CASCADE"))
    sequence: Mapped[int] = mapped_column(Integer)
    state: Mapped[dict] = mapped_column(JSON)


class Change(Owned, Base):
    __tablename__ = "playlist_changes"
    snapshot_id: Mapped[str] = mapped_column(
        ForeignKey("playlist_snapshots.id", ondelete="CASCADE"), unique=True
    )
    playlist_id: Mapped[str] = mapped_column(ForeignKey("playlists.id", ondelete="CASCADE"), index=True)
    detail: Mapped[dict] = mapped_column(JSON)


class ImportPreview(Owned, Base):
    __tablename__ = "import_previews"
    source: Mapped[str] = mapped_column(String(24))
    payload: Mapped[dict] = mapped_column(JSON)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    result: Mapped[dict | None] = mapped_column(JSON)


class MatchDecision(Owned, Base):
    __tablename__ = "match_decisions"
    __table_args__ = (UniqueConstraint("user_id", "left_id", "right_id"),)
    left_id: Mapped[str] = mapped_column(ForeignKey("tracks.id", ondelete="CASCADE"))
    right_id: Mapped[str] = mapped_column(ForeignKey("tracks.id", ondelete="CASCADE"))
    status: Mapped[str] = mapped_column(String(12))
    confidence: Mapped[float] = mapped_column(Float)


class Feedback(Owned, Base):
    __tablename__ = "recommendation_feedback"
    __table_args__ = (UniqueConstraint("user_id", "track_id"),)
    track_id: Mapped[str] = mapped_column(ForeignKey("tracks.id", ondelete="CASCADE"))
    action: Mapped[str] = mapped_column(String(24))


class Conversation(Owned, Base):
    __tablename__ = "ai_conversations"
    title: Mapped[str] = mapped_column(String(180))


class Message(Owned, Base):
    __tablename__ = "ai_messages"
    conversation_id: Mapped[str] = mapped_column(
        ForeignKey("ai_conversations.id", ondelete="CASCADE"), index=True
    )
    role: Mapped[str] = mapped_column(String(12))
    content: Mapped[str] = mapped_column(Text)
    evidence: Mapped[list] = mapped_column(JSON)
    usage: Mapped[int | None] = mapped_column(Integer)


class Report(Owned, Base):
    __tablename__ = "ai_reports"
    title: Mapped[str] = mapped_column(String(180))
    markdown: Mapped[str] = mapped_column(Text)


class ResearchRun(Owned, Base):
    __tablename__ = "analytics_snapshots"
    parameters: Mapped[dict] = mapped_column(JSON)
    result: Mapped[dict] = mapped_column(JSON)


class SyncJob(Owned, Base):
    __tablename__ = "provider_sync_jobs"
    source: Mapped[str] = mapped_column(String(24))
    action: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(30))
    detail: Mapped[dict] = mapped_column(JSON)


class AuditLog(Owned, Base):
    __tablename__ = "audit_logs"
    action: Mapped[str] = mapped_column(String(80))
