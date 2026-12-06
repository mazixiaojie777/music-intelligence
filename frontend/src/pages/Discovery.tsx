import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Compass, ListPlus, ThumbsDown, ThumbsUp } from 'lucide-react';
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { TrackList } from '../components/TrackList';
import { Button, Empty, ErrorLine, Header, Loading, Pager, Panel } from '../components/ui';
import { useData } from '../hooks/useData';
import { api, params } from '../services/api';
import type { Page, Playlist, RecommendationResult, Track } from '../types/music';

type Action = 'like' | 'dislike' | 'saved' | 'heard' | 'dismiss';

export function Discovery() {
  const [q, setQ] = useState('');
  const [genre, setGenre] = useState('');
  const [decade, setDecade] = useState('');
  const [playlist, setPlaylist] = useState('');
  const [offset, setOffset] = useState(0);
  const cache = useQueryClient();
  const results = useData<RecommendationResult>('/recommendations' + params({ q, genre, decade }));
  const catalog = useData<Page<Track>>('/tracks' + params({ q, source: 'candidate', offset }));
  const playlists = useData<Page<Playlist>>('/playlists?source=local&limit=100');
  const feedback = useMutation({
    mutationFn: (body: {track_id: string; action: Action}) => api('/recommendations/feedback', {method:'POST', body}),
    onSuccess: () => cache.invalidateQueries({predicate: (query) => String(query.queryKey[1]).startsWith('/recommendations')}),
  });
  const append = useMutation({
    mutationFn: (track_id: string) => api<{ added: boolean }>(`/playlists/${playlist}/tracks`,
      {method:'POST', body:{ track_id }}),
    onSuccess: () => cache.invalidateQueries(),
  });
  return <><Header title="音乐发现" description="在授权候选库中查找与收藏相似的作品。"
    actions={<Link className="button primary" to="/candidates"><Compass size={16}/> 导入候选库</Link>}/>
    <Panel><div className="filters">
      <label>搜索<input value={q} maxLength={200} placeholder="歌曲、艺人、专辑或标签"
        onChange={(event) => { setQ(event.target.value); setOffset(0); }}/></label>
      <label>流派<input value={genre} maxLength={80} onChange={(event) => setGenre(event.target.value)}/></label>
      <label>发行年代<select value={decade} onChange={(event) => setDecade(event.target.value)}><option value="">全部年代</option>
        {Array.from({length: 13}, (_, i) => 2020 - i * 10).map((year) => <option key={year} value={`${year}s`}>{year}s</option>)}</select></label>
      <label>添加到本地歌单<select value={playlist} onChange={(event) => setPlaylist(event.target.value)}>
        <option value="">选择歌单</option>{playlists.data?.items.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
      </select></label>
    </div></Panel>
    <Panel title="为你推荐" note="依据收藏中的艺术家、流派、标签与发行年代计算相似度。">
      <ErrorLine error={results.error || feedback.error || append.error || playlists.error}/>{results.isPending && <Loading/>}
      {feedback.isSuccess && <p className="success" role="status">已保存反馈</p>}
      {append.isSuccess && <p className="success" role="status">{append.data.added ? '已加入歌单' : '歌曲已在歌单中'}</p>}
      {results.data?.items.length ? <div className="stack">{results.data.items.map(({track, reasons, confidence}) =>
        <article key={track.id} className="recommendation">
          <strong>{track.title}</strong><p>{track.artist}{track.album && ` · ${track.album}`} · 授权候选库</p>
          <p>{reasons.join(' · ')} · 相似度 {Math.round(confidence * 100)}%</p>
          <div className="actions">
            <Button onClick={() => feedback.mutate({track_id: track.id, action: 'like'})} disabled={feedback.isPending}><ThumbsUp size={15}/> 喜欢</Button>
            <Button onClick={() => feedback.mutate({track_id: track.id, action: 'dislike'})} disabled={feedback.isPending}><ThumbsDown size={15}/> 不喜欢</Button>
            {(['heard', 'saved', 'dismiss'] as const).map((action, index) => <Button key={action} tone="quiet"
              onClick={() => feedback.mutate({track_id: track.id, action})} disabled={feedback.isPending}>
              {['已听过', '已收藏', '不感兴趣'][index]}</Button>)}
            {playlist && <Button onClick={() => append.mutate(track.id)} disabled={append.isPending}><ListPlus size={15}/> 加入歌单</Button>}
          </div>
        </article>)}</div> : results.data && <Empty title={results.data.status === 'needs_candidates' ? '还没有候选曲目'
          : results.data.status === 'needs_profile' ? '还没有可用的音乐画像' : '当前筛选下暂无相似作品'}
          to={results.data.status === 'needs_candidates' ? '/candidates' : results.data.status === 'needs_profile' ? '/import' : undefined}/>}
    </Panel>
    <Panel title="候选资料库" note="可以直接浏览或加入本地歌单。">
      <ErrorLine error={catalog.error}/>{catalog.isPending && <Loading/>}
      {catalog.data && <><TrackList tracks={catalog.data.items} action={playlist ? (track) =>
        <Button onClick={() => append.mutate(track.id)} disabled={append.isPending}>加入歌单</Button> : undefined}/>
      <Pager offset={offset} limit={30} total={catalog.data.total} move={(direction) => setOffset(offset + direction)}/></>}
    </Panel>
  </>;
}
