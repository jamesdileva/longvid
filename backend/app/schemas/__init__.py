"""API schemas (contract source for the frontend)."""

from app.schemas.analysis import EventRead, SceneRead
from app.schemas.candidates import CandidateRead, CandidateStatusUpdate
from app.schemas.clips import ClipGenerateRequest, ClipRead, ClipReeditRequest, ClipUpdate
from app.schemas.content_profiles import ContentProfileRead
from app.schemas.editing import EditingProfileRead
from app.schemas.exports import ExportCreate, ExportPresetRead, ExportRead
from app.schemas.feedback import (
    CategoryPreferenceRead,
    FeedbackRead,
    FeedbackSummaryRead,
    PreferenceProfileRead,
    ProfilePreferenceRead,
)
from app.schemas.health import HealthResponse
from app.schemas.jobs import JobProcessRequest, JobRead, JobSummaryRead
from app.schemas.projects import (
    CleanupResult,
    ProjectCreate,
    ProjectRead,
    ProjectUpdate,
    StorageRead,
)
from app.schemas.settings import SystemSettingsRead
from app.schemas.transcripts import TranscriptRead, TranscriptSegmentRead
from app.schemas.videos import (
    VideoContentProfileUpdate,
    VideoImportRequest,
    VideoRead,
)
from app.schemas.watched_folders import (
    WatchedFolderCreate,
    WatchedFolderRead,
    WatchedFolderUpdate,
)

__all__ = [
    "CandidateRead",
    "CandidateStatusUpdate",
    "CategoryPreferenceRead",
    "CleanupResult",
    "ClipGenerateRequest",
    "ClipRead",
    "ClipReeditRequest",
    "ClipUpdate",
    "ContentProfileRead",
    "EditingProfileRead",
    "EventRead",
    "ExportCreate",
    "ExportPresetRead",
    "ExportRead",
    "FeedbackRead",
    "FeedbackSummaryRead",
    "HealthResponse",
    "JobProcessRequest",
    "JobRead",
    "JobSummaryRead",
    "PreferenceProfileRead",
    "ProfilePreferenceRead",
    "ProjectCreate",
    "ProjectRead",
    "ProjectUpdate",
    "SceneRead",
    "StorageRead",
    "SystemSettingsRead",
    "TranscriptRead",
    "TranscriptSegmentRead",
    "VideoContentProfileUpdate",
    "VideoImportRequest",
    "VideoRead",
    "WatchedFolderCreate",
    "WatchedFolderRead",
    "WatchedFolderUpdate",
]
