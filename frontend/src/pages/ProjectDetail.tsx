import { useEffect, useRef, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import AutoClipsPanel from '../components/AutoClipsPanel';
import CandidatesPanel from '../components/CandidatesPanel';
import ClipsPanel from '../components/ClipsPanel';
import FeedbackPanel from '../components/FeedbackPanel';
import PreferencesPanel from '../components/PreferencesPanel';
import StoragePanel from '../components/StoragePanel';
import VideoCard from '../components/VideoCard';
import VideoImportForm from '../components/VideoImportForm';
import WatchedFoldersPanel from '../components/WatchedFoldersPanel';
import { getProject, updateProject } from '../services/projects';
import { deleteVideo, importVideo, listVideos } from '../services/videos';
import { generateCandidates } from '../services/candidates';
import { listContentProfiles, updateContentProfile } from '../services/contentProfiles';
import { listVideoJobs, processVideo } from '../services/jobs';
import type { Project } from '../types/project';
import type { Video } from '../types/video';
import type { ContentProfile } from '../types/contentProfile';
import type { Job } from '../types/job';
import { isActiveJob } from '../types/job';
import { formatTimestamp, pluralize } from '../utils/format';

const JOB_POLL_INTERVAL_MS = 1500;

export default function ProjectDetail() {
  const { id = '' } = useParams();
  const [project, setProject] = useState<Project | null>(null);
  const [videos, setVideos] = useState<Video[]>([]);
  const [contentProfiles, setContentProfiles] = useState<ContentProfile[]>([]);
  const [jobsByVideo, setJobsByVideo] = useState<Record<number, Job[]>>({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [clipsRefreshKey, setClipsRefreshKey] = useState(0);
  const videoElements = useRef(new Map<number, HTMLVideoElement | null>());

  const registerVideoElement = (videoId: number, element: HTMLVideoElement | null) => {
    videoElements.current.set(videoId, element);
  };

  function seekVideo(videoId: number, seconds: number) {
    const element = videoElements.current.get(videoId);
    if (!element) return;
    element.currentTime = seconds;
    void element.play().catch(() => undefined);
  }

  useEffect(() => {
    let active = true;
    async function load() {
      setLoading(true);
      setError(null);
      try {
        const [loadedProject, loadedVideos, loadedProfiles] = await Promise.all([
          getProject(id),
          listVideos(id),
          listContentProfiles(),
        ]);
        if (!active) return;
        setProject(loadedProject);
        setVideos(loadedVideos);
        setContentProfiles(loadedProfiles);
      } catch (err) {
        if (active) setError(err instanceof Error ? err.message : 'Failed to load project');
      } finally {
        if (active) setLoading(false);
      }
    }
    void load();
    return () => {
      active = false;
    };
  }, [id]);

  // Load jobs for the visible videos, then poll while any job is active.
  useEffect(() => {
    if (videos.length === 0) {
      setJobsByVideo({});
      return;
    }
    let active = true;
    async function loadJobs() {
      try {
        const entries = await Promise.all(
          videos.map(async (video) => [video.id, await listVideoJobs(video.id)] as const),
        );
        if (active) setJobsByVideo(Object.fromEntries(entries));
      } catch (err) {
        if (active) setError(err instanceof Error ? err.message : 'Failed to load jobs');
      }
    }
    void loadJobs();
    return () => {
      active = false;
    };
  }, [videos]);

  const hasActiveJobs = Object.values(jobsByVideo).some((jobs) => jobs.some(isActiveJob));

  // When jobs settle, reload videos so generated state (e.g. audio_path) appears.
  const hadActiveJobs = useRef(false);
  useEffect(() => {
    if (hasActiveJobs) {
      hadActiveJobs.current = true;
      return;
    }
    if (!hadActiveJobs.current) return;
    hadActiveJobs.current = false;
    let active = true;
    void listVideos(id).then((fresh) => {
      if (active) setVideos(fresh);
    });
    return () => {
      active = false;
    };
  }, [hasActiveJobs, id]);

  useEffect(() => {
    if (!hasActiveJobs) return;
    const timer = setInterval(() => {
      void Promise.all(
        videos.map(async (video) => [video.id, await listVideoJobs(video.id)] as const),
      ).then((entries) => setJobsByVideo(Object.fromEntries(entries)));
    }, JOB_POLL_INTERVAL_MS);
    return () => clearInterval(timer);
  }, [hasActiveJobs, videos]);

  async function handleImport(path: string) {
    setError(null);
    try {
      await importVideo(id, path);
      setVideos(await listVideos(id));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to import video');
    }
  }

  async function handleExtractAudio(video: Video) {
    setError(null);
    try {
      await processVideo(video.id, 'extract_audio');
      const jobs = await listVideoJobs(video.id);
      setJobsByVideo((current) => ({ ...current, [video.id]: jobs }));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to start extraction');
    }
  }

  async function handleTranscribe(video: Video) {
    setError(null);
    try {
      await processVideo(video.id, 'transcribe');
      const jobs = await listVideoJobs(video.id);
      setJobsByVideo((current) => ({ ...current, [video.id]: jobs }));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to start transcription');
    }
  }

  async function handleAnalyze(video: Video) {
    setError(null);
    try {
      await processVideo(video.id, 'analyze_events');
      const jobs = await listVideoJobs(video.id);
      setJobsByVideo((current) => ({ ...current, [video.id]: jobs }));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to start analysis');
    }
  }

  async function handleTrackSubjects(video: Video) {
    setError(null);
    try {
      await processVideo(video.id, 'track_subjects');
      const jobs = await listVideoJobs(video.id);
      setJobsByVideo((current) => ({ ...current, [video.id]: jobs }));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to start subject tracking');
    }
  }

  async function handleGenerateCandidates(video: Video) {
    setError(null);
    try {
      await generateCandidates(video.id);
      const jobs = await listVideoJobs(video.id);
      setJobsByVideo((current) => ({ ...current, [video.id]: jobs }));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to start candidate generation');
    }
  }

  async function handleContentProfileChange(videoId: number, contentProfile: string) {
    setError(null);
    try {
      const updated = await updateContentProfile(videoId, contentProfile);
      setVideos((current) =>
        current.map((video) => (video.id === updated.id ? updated : video)),
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to update content profile');
    }
  }

  async function handleRefreshJobs(videoId: number) {
    try {
      const jobs = await listVideoJobs(videoId);
      setJobsByVideo((current) => ({ ...current, [videoId]: jobs }));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to refresh jobs');
    }
  }

  async function handleDeleteVideo(videoId: number) {
    setError(null);
    try {
      await deleteVideo(videoId);
      setVideos(await listVideos(id));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to delete video');
    }
  }

  // Auto clips were applied: refresh counts, job state, and the clips list.
  async function handleAutoClipsApplied() {
    setClipsRefreshKey((current) => current + 1);
    try {
      setProject(await getProject(id));
    } catch {
      // Counts refresh on the next load; the clips list already refreshed.
    }
    for (const video of videos) {
      void handleRefreshJobs(video.id);
    }
  }

  // A watched-folder scan imported new videos; reload the list.
  async function handleVideosChanged() {
    try {
      setVideos(await listVideos(id));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to reload videos');
    }
  }

  async function toggleStatus() {
    if (!project) return;
    const next = project.status === 'active' ? 'archived' : 'active';
    try {
      setProject(await updateProject(project.id, { status: next }));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to update project');
    }
  }

  if (loading) return <p className="empty-note">Loading project…</p>;
  if (error || !project) {
    return (
      <section>
        <p className="error-note" role="alert">
          {error ?? 'Project not found'}
        </p>
        <Link to="/projects">Back to projects</Link>
      </section>
    );
  }

  return (
    <section>
      <p>
        <Link to="/projects">← All projects</Link>
      </p>
      <h1>{project.name}</h1>
      <div className="panel">
        <h2>Overview</h2>
        <dl className="detail-grid">
          <dt>Status</dt>
          <dd data-testid="project-status">{project.status}</dd>
          <dt>Description</dt>
          <dd>{project.description ?? '—'}</dd>
          <dt>Videos</dt>
          <dd>{pluralize(videos.length, 'video')}</dd>
          <dt>Workspace</dt>
          <dd>
            <code>{project.workspace_path}</code>
          </dd>
          <dt>Created</dt>
          <dd>{formatTimestamp(project.created_at)}</dd>
          <dt>Updated</dt>
          <dd>{formatTimestamp(project.updated_at)}</dd>
        </dl>
        <div className="card-actions">
          <button type="button" onClick={() => void toggleStatus()}>
            {project.status === 'active' ? 'Archive' : 'Reactivate'}
          </button>
        </div>
        <StoragePanel projectId={id} />
      </div>

      <div className="panel">
        <h2>Videos</h2>
        <VideoImportForm onImport={handleImport} />
        {error && (
          <p className="error-note" role="alert">
            {error}
          </p>
        )}
        {videos.length === 0 ? (
          <p className="empty-note" data-testid="videos-empty">
            No videos imported yet. Supported formats: MP4, MOV, MKV, WebM, AVI.
          </p>
        ) : (
          <ul className="video-grid" data-testid="video-list">
            {videos.map((video) => (
              <VideoCard
                key={video.id}
                video={video}
                jobs={jobsByVideo[video.id] ?? []}
                onExtractAudio={handleExtractAudio}
                onTranscribe={handleTranscribe}
                onAnalyze={handleAnalyze}
                onTrackSubjects={handleTrackSubjects}
                onGenerateCandidates={handleGenerateCandidates}
                onDelete={handleDeleteVideo}
                contentProfiles={contentProfiles}
                onContentProfileChange={handleContentProfileChange}
                registerElement={(element) => registerVideoElement(video.id, element)}
              />
            ))}
          </ul>
        )}
      </div>

      <div className="panel">
        <h2>Watched Folders</h2>
        <p className="empty-note">
          New videos in watched folders are imported and processed automatically.
        </p>
        <WatchedFoldersPanel projectId={id} onVideosChanged={() => void handleVideosChanged()} />
      </div>

      <div className="panel">
        <h2>Automatic Top Clips</h2>
        <p className="empty-note">
          When enabled, each video's best qualifying moments are turned into finished clips
          automatically — for example the top 5, under 60 seconds, in 9:16 with captions.
        </p>
        <AutoClipsPanel
          project={project}
          onProjectChange={setProject}
          onClipsApplied={() => void handleAutoClipsApplied()}
        />
      </div>

      <div className="panel">
        <h2>Highlights</h2>
        <CandidatesPanel
          projectId={id}
          videos={videos.map((video) => ({
            id: video.id,
            filename: video.filename,
            preview_url: video.preview_url,
          }))}
          onSeekVideo={seekVideo}
        />
      </div>

      <div className="panel">
        <h2>Clips</h2>
        <ClipsPanel
          key={clipsRefreshKey}
          projectId={id}
          videos={videos.map((video) => ({
            id: video.id,
            filename: video.filename,
            duration_seconds: video.duration_seconds,
          }))}
          onJobsChanged={(videoId) => void handleRefreshJobs(videoId)}
        />
      </div>

      <div className="panel">
        <h2>Learning From You</h2>
        <p className="empty-note">
          Every accept, reject, edit, and export is recorded so LongVid can learn your
          taste over time.
        </p>
        <FeedbackPanel projectId={id} />
        <h3>What LongVid Has Learned</h3>
        <PreferencesPanel projectId={id} />
      </div>
    </section>
  );
}
