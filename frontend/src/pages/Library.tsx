import { useMutation, useQueryClient } from '@tanstack/react-query';
import { ListRestart, Search, Upload } from 'lucide-react';
import { useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { TrackList } from '../components/TrackList';
import { Button, Empty, ErrorLine, Header, Loading, Pager, Panel } from '../components/ui';
import { useData } from '../hooks/useData';
import { api, params } from '../services/api';
import { sourceNames, type Page, type Track } from '../types/music';

export function Library() {
  const [q, setQ] = useState('');
  const [source, setSource] = useState('');
  const [offset, setOffset] = useState(0);
  const [keeper, setKeeper] = useState<Track | null>(null);
  const [bulkOpen, setBulkOpen] = useState(false);
  const [cleanupMessage, setCleanupMessage] = useState('');
  const tracks = useData<Page<Track>>('/tracks' + params({ q, source, offset }));
  function cleanupDone(count: number) {
    setKeeper(null); setBulkOpen(false); setOffset(0);
    setCleanupMessage(`已删除 ${count} 条重复记录，歌单引用已合并。`);
  }
  return <><Header title="音乐资料库" description="浏览已导入的标准化曲目。" actions={
    <div className="actions"><Button onClick={() => { setCleanupMessage(''); setBulkOpen(true); }}>
      <ListRestart size={17}/>一键清理重复</Button>
      <Link className="button primary" to="/import"><Upload size={17}/> 导入文件</Link></div>}/>
    <Panel><div className="filters">
      <label>搜索曲目、艺人或专辑<div className="search-field"><Search size={16}/><input value={q}
        onChange={(event) => { setQ(event.target.value); setOffset(0); }} maxLength={200} placeholder="搜索音乐"/></div></label>
      <label>来源<select value={source} onChange={(event) => { setSource(event.target.value); setOffset(0); }}>
        <option value="">全部资料库</option><option value="local">本地文件</option><option value="netease">网易云文件</option>
        <option value="candidate">授权候选库</option>
      </select></label>
    </div></Panel>
    <Panel title="曲目" note={tracks.data ? `共 ${tracks.data.total} 首。可从想保留的曲目发起重复清理。` : undefined}>
      {cleanupMessage && <p className="success" role="status">{cleanupMessage}</p>}
      <ErrorLine error={tracks.error}/>{tracks.isPending && <Loading/>}
      {tracks.data && <><TrackList tracks={tracks.data.items} action={(track) =>
        (track.source === 'local' || track.source === 'netease') && <Button tone="quiet"
          aria-label={`检查重复 ${track.title}`} onClick={() => { setCleanupMessage(''); setKeeper(track); }}>
          <ListRestart size={16}/>检查重复</Button>}/>
        <Pager offset={offset} limit={30} total={tracks.data.total} move={(direction) => setOffset(offset + direction)}/></>}
    </Panel>
    {keeper && <DuplicateDialog keep={keeper} close={() => setKeeper(null)} onDone={() => cleanupDone(1)}/>}
    {bulkOpen && <BulkCleanupDialog close={() => setBulkOpen(false)} onDone={cleanupDone}/>}
  </>;
}

function trackDetails(track: Track) {
  return [sourceNames[track.source], track.album ?? '专辑未填写', track.version || '版本未标注',
    track.duration_ms ? `${Math.round(track.duration_ms / 1000)} 秒` : null, track.isrc].filter(Boolean).join(' · ');
}

type BulkPreview = { token: string; count: number; skipped: number; groups: { keep: Track; remove: Track[] }[] };

function BulkCleanupDialog({ close, onDone }: { close: () => void; onDone: (count: number) => void }) {
  const path = '/tracks/duplicates/bulk';
  const preview = useData<BulkPreview>(path);
  const cache = useQueryClient();
  const cleanup = useMutation({
    mutationFn: (token: string) => api<{ count: number }>(path, { method: 'POST', body: { token, confirmed: true } }),
    onSuccess: (result) => { onDone(result.count); return cache.invalidateQueries(); },
  });
  const plan = preview.data;
  return <dialog className="panel duplicate-dialog" aria-labelledby="bulk-cleanup-title"
    ref={(dialog) => { if (dialog && !dialog.open) dialog.showModal(); }}
    onClose={close} onCancel={(event) => { if (cleanup.isPending) event.preventDefault(); }}>
    <div className="stack">
      <header className="panel-heading"><h2 id="bulk-cleanup-title">一键清理重复</h2>
        <Button tone="quiet" disabled={cleanup.isPending} onClick={close}>关闭</Button></header>
      <p className="muted">扫描资料库中的本地和网易云曲目，各来源分别处理。歌单和播放记录会指向保留的曲目。</p>
      <ErrorLine error={cleanup.error || preview.error}/>
      {(cleanup.error || preview.error) && <div><Button onClick={() => { cleanup.reset(); void preview.refetch(); }}>
        重新扫描</Button></div>}
      {preview.isFetching && <Loading/>}
      {plan && <>
        <p>共找到 <strong>{plan.count}</strong> 条可清理的重复记录。{plan.skipped > 0 && `另有 ${plan.skipped} 组资料冲突，已保留。`}</p>
        {plan.count > 0 ? <>
          <div className="actions"><Button tone="danger" disabled={cleanup.isPending || preview.isFetching || cleanup.isError || preview.isError}
            onClick={() => cleanup.mutate(plan.token)}>确认删除 {plan.count} 条重复记录</Button></div>
          <div className="stack bulk-cleanup-groups">{plan.groups.map(({ keep, remove }) => <section className="row-block" key={keep.id}>
            <div><strong>保留 {keep.title} · {keep.artist}</strong><p>{trackDetails(keep)}</p>
              {remove.map((track) => <p key={track.id}>删除 {track.title} · {trackDetails(track)}</p>)}</div>
          </section>)}</div>
        </> : <Empty title="没有找到可批量清理的重复记录"/>}
      </>}
    </div>
  </dialog>;
}

function DuplicateDialog({ keep, close, onDone }: { keep: Track; close: () => void; onDone: () => void }) {
  const path = `/tracks/${keep.id}/duplicates`;
  const candidates = useData<Track[]>(path);
  const cache = useQueryClient();
  const cleanup = useMutation({
    mutationFn: (removeId: string) => api(path, { method: 'POST', body: { remove_id: removeId, confirmed: true } }),
    onSuccess: () => { onDone(); return cache.invalidateQueries(); },
  });
  return <dialog className="panel duplicate-dialog" aria-labelledby="cleanup-title"
    ref={(dialog) => { if (dialog && !dialog.open) dialog.showModal(); }}
    onClose={close} onCancel={(event) => { if (cleanup.isPending) event.preventDefault(); }}>
    <div className="stack">
      <header className="panel-heading"><h2 id="cleanup-title">清理重复歌曲</h2>
        <Button tone="quiet" disabled={cleanup.isPending} onClick={close}>关闭</Button></header>
      <div className="row-block"><div><strong>保留 {keep.title} · {keep.artist}</strong><p>{trackDetails(keep)}</p></div></div>
      <p className="muted">候选来自同一来源。请对照专辑和录音信息。删除后，歌单和收听记录会指向保留的曲目。</p>
      <ErrorLine error={cleanup.error || candidates.error}/>
      {candidates.isPending && <Loading/>}
      {candidates.data?.length === 0 && <Empty title="没有找到可清理的重复记录"/>}
      {candidates.data?.map((track) => <div className="row-block" key={track.id}><div>
        <strong>{track.title} · {track.artist}</strong><p>{trackDetails(track)}</p></div>
        <Button tone="danger" disabled={cleanup.isPending} onClick={() => {
          if (window.confirm(`删除「${track.title}」的这条重复记录，并将歌单和播放记录合并到保留的版本？`)) {
            cleanup.mutate(track.id);
          }
        }}>删除这条重复记录</Button>
      </div>)}
    </div>
  </dialog>;
}

type Group = { id: string; name: string; artist: string; count: number };
export function CollectionEntities({ kind }: {kind: 'artists' | 'albums'}) {
  const [q, setQ] = useState('');
  const [offset, setOffset] = useState(0);
  const result = useData<Page<Group>>(`/${kind}` + params({ q, offset }));
  const title = kind === 'artists' ? '艺术家' : '专辑';
  return <><Header title={title} description={`浏览已导入资料中的${title}。`}/>
    <Panel><label>搜索{title}<input value={q} maxLength={200} onChange={(event) => { setQ(event.target.value); setOffset(0); }}/></label></Panel>
    <Panel>{result.isPending && <Loading/>}<ErrorLine error={result.error}/>
      {result.data?.items.length ? <ul className="simple-list">{result.data.items.map((entry) => <li key={entry.id}>
        <Link className="text-link" to={`/${kind}/${entry.id}`}>{entry.name}</Link>
        <small>{kind === 'albums' ? entry.artist + ' · ' : ''}{entry.count} 首</small></li>)}</ul>
        : result.data && <Empty title={`暂无${title}`} to="/import"/>}
      {result.data && <Pager offset={offset} limit={30} total={result.data.total} move={(direction) => setOffset(offset + direction)}/>}
    </Panel></>;
}

export function EntityTracks({ kind }: {kind: 'artists' | 'albums'}) {
  const { id } = useParams();
  const [offset, setOffset] = useState(0);
  const anchor = useData<Track>(`/tracks/${id}`);
  const result = useData<Page<Track>>(`/${kind}/${id}` + params({ offset }));
  return <><Header title={(kind === 'artists' ? anchor.data?.artist : anchor.data?.album) || '曲目列表'}
    actions={<Link to={`/${kind}`} className="button secondary">返回列表</Link>}/>
    <Panel><ErrorLine error={result.error || anchor.error}/>{result.isPending && <Loading/>}
      {result.data && <><TrackList tracks={result.data.items}/>
        <Pager offset={offset} limit={30} total={result.data.total} move={(direction) => setOffset(offset + direction)}/></>}
    </Panel></>;
}
