import { Music2 } from 'lucide-react';
import type { ReactNode } from 'react';
import { sourceNames, type Track } from '../types/music';
import { Empty } from './ui';

export function TrackList({ tracks, action }: { tracks: Track[]; action?: (track: Track, index: number) => ReactNode }) {
  if (!tracks.length) return <Empty title="暂无曲目"/>;
  return <ul className="track-list">{tracks.map((track, index) => <li key={`${track.id}:${index}`}>
    <span className="track-icon" aria-hidden="true"><Music2 size={17}/></span>
    <div className="track-title"><strong>{track.title}</strong><small>{track.artist}{track.version && ` · ${track.version}`}</small></div>
    <span className="track-album">{track.album || '—'}</span>
    <span className="pill track-source">{sourceNames[track.source]}</span>
    {track.official_url && <a className="text-link track-official" href={track.official_url} target="_blank" rel="noreferrer">官方详情</a>}
    {action && <div className="track-action">{action(track, index)}</div>}
  </li>)}</ul>;
}
