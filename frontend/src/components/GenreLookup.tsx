import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useEffect, useRef, useState } from 'react';
import { api } from '../services/api';
import { Button, ErrorLine } from './ui';

type GenreMatch = { id: string; title: string; artist: string; genres: string[]; url: string };
export type GenreLookupStatus = {
  remaining: number; filled: number; unmatched: number; suggestion_count: number;
  suggestions: (GenreMatch & { status: 'album' | 'artist' })[];
  recent_filled: (GenreMatch & { status: 'recording' | 'accepted'; basis?: 'album' | 'artist' })[];
};

const endpoint = '/analytics/genres/lookup';

export function GenreLookup({ status }: { status: GenreLookupStatus }) {
  const cache = useQueryClient();
  const active = useRef<AbortController | null>(null);
  const pauseRequested = useRef(false);
  const [remaining, setRemaining] = useState<number | null>(null);
  useEffect(() => () => active.current?.abort(), []);

  const lookup = useMutation({
    mutationFn: async () => {
      const controller = new AbortController();
      pauseRequested.current = false;
      active.current = controller;
      try {
        let pending = status.remaining;
        while (pending && !controller.signal.aborted && !pauseRequested.current) {
          const batch = await api<{ remaining: number }>(endpoint, {
            method: 'POST', body: { authorized: true }, signal: controller.signal,
          });
          pending = batch.remaining;
          setRemaining(pending);
        }
      } finally {
        active.current = null;
      }
    },
    onSettled: async () => { await cache.invalidateQueries(); setRemaining(null); },
  });
  const decision = useMutation({
    mutationFn: ({ track_id, accept }: { track_id: string; accept: boolean }) =>
      api('/analytics/genres/suggestion', { method: 'POST', body: { track_id, accept } }),
    onSuccess: () => cache.invalidateQueries(),
  });

  return <div className="stack">
    <small className="muted">发起查询后会向 MusicBrainz 发送待补全歌曲的名称、歌手、专辑或录音编号。</small>
    <div className="actions">
      <Button disabled={lookup.isPending || decision.isPending || !status.remaining} onClick={() => lookup.mutate()}>
        {lookup.isPending ? '正在查询流派' : '用 MusicBrainz 自动补全'}
      </Button>
      {lookup.isPending && <Button tone="quiet" onClick={() => { pauseRequested.current = true; }}>本批完成后暂停</Button>}
    </div>
    <small role="status" className="muted">待查询 {remaining ?? status.remaining} 首 · 已补全 {status.filled} 首 · 待确认 {status.suggestion_count} 首 · 暂无可靠结果 {status.unmatched} 首</small>
    <ErrorLine error={(lookup.error?.name === 'AbortError' ? null : lookup.error) || decision.error}/>
    {status.suggestions.length > 0 && <details className="details"><summary>确认流派建议</summary>
      <ul className="simple-list">{status.suggestions.map((item) => <li key={item.id}>
        <div className="stack"><span>{item.title} · {item.artist}</span>
          <small>{item.genres.join(' / ')} · <a className="text-link" href={item.url} target="_blank" rel="noreferrer">
            MusicBrainz {item.status === 'album' ? '专辑' : '歌手'}标签</a></small>
          <div className="actions">
            <Button disabled={lookup.isPending || decision.isPending} onClick={() => decision.mutate({ track_id: item.id, accept: true })}>采用</Button>
            <Button tone="quiet" disabled={lookup.isPending || decision.isPending} onClick={() => decision.mutate({ track_id: item.id, accept: false })}>忽略</Button>
          </div>
        </div>
      </li>)}</ul>
    </details>}
    {status.recent_filled.length > 0 && <details className="details"><summary>最近补全的流派来源</summary>
      <ul className="simple-list">{status.recent_filled.map((item) => <li key={item.id}>
        <span>{item.title} · {item.artist} · {item.genres.join(' / ')}</span>
        <small><a className="text-link" href={item.url} target="_blank" rel="noreferrer">
          MusicBrainz {item.status === 'recording' ? '录音' : item.basis === 'album' ? '专辑建议' : '歌手建议'}
        </a></small>
      </li>)}</ul>
    </details>}
    <small className="muted">联网流派来自 <a className="text-link" href="https://musicbrainz.org/doc/Genre" target="_blank" rel="noreferrer">MusicBrainz 社区标签</a>。</small>
  </div>;
}
