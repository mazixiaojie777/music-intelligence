import { useMutation, useQueryClient } from '@tanstack/react-query';
import { ArrowDown, ArrowUp, Download, FolderPlus, ListRestart, Plus, Trash2 } from 'lucide-react';
import { useState, type FormEvent } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { TrackList } from '../components/TrackList';
import { Button, Empty, ErrorLine, Header, Loading, Pager, Panel } from '../components/ui';
import { useData } from '../hooks/useData';
import { api, download, formatDate, params } from '../services/api';
import { sourceNames, type Change, type Page, type Playlist, type PlaylistDetail, type Track } from '../types/music';

type Snapshot = { id: string; sequence: number; created_at: string; track_count: number };
type SnapshotDetail = { state: { name: string; tracks: { id: string; title: string; artist: string }[] } };

export function Playlists() {
  const [q, setQ] = useState('');
  const [offset, setOffset] = useState(0);
  const items = useData<Page<Playlist>>('/playlists' + params({ q, offset }));
  const cache = useQueryClient();
  const navigate = useNavigate();
  const create = useMutation({
    mutationFn: (body: object) => api<Playlist>('/playlists', { method: 'POST', body }),
    onSuccess: (playlist) => { void cache.invalidateQueries(); navigate(`/playlists/${playlist.id}`); },
  });
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    create.mutate(Object.fromEntries(new FormData(event.currentTarget)));
  }
  return <><Header title="歌单" description="整理收藏、编辑顺序并查看每次变化。" actions={
    <Link className="button secondary" to="/sga">SGA Heat Check</Link>}/>
    <div className="two-grid"><Panel title="新建歌单"><form className="stack" onSubmit={submit}>
      <label>歌单名称<input name="name" required maxLength={180}/></label>
      <label>分类<input name="category" maxLength={80} placeholder="可选"/></label>
      <Button type="submit" tone="primary" disabled={create.isPending}><FolderPlus size={16}/> 创建歌单</Button>
      <ErrorLine error={create.error}/>
    </form></Panel>
    <Panel title="查找歌单"><label>名称或分类<input value={q} maxLength={180}
      onChange={(event) => {setQ(event.target.value); setOffset(0);}}/></label></Panel></div>
    <Panel title="我的歌单"><ErrorLine error={items.error}/>{items.isPending && <Loading/>}
      {items.data?.items.length ? <ul className="simple-list">{items.data.items.map((item) => <li key={item.id}>
        <Link className="text-link" to={`/playlists/${item.id}`}>{item.name}</Link>
        <small>{item.category && `${item.category} · `}{sourceNames[item.source]} · {item.track_count} 首</small></li>)}</ul>
        : items.data && <Empty title="暂无歌单" to="/netease"/>}
      {items.data && <Pager offset={offset} limit={30} total={items.data.total} move={(direction) => setOffset(offset + direction)}/>}
    </Panel></>;
}

export function PlaylistPage() {
  const { id } = useParams();
  const base = `/playlists/${id}`;
  const result = useData<PlaylistDetail>(base);
  return <><Header title={result.data?.name ?? '歌单详情'} description={result.data &&
    `${sourceNames[result.data.source]} · ${result.data.track_count} 首曲目`}
    actions={<Link className="button secondary" to="/playlists">返回歌单</Link>}/>
    <ErrorLine error={result.error}/>{result.isPending && <Loading/>}
    {result.data && <PlaylistEditor key={result.data.id} base={base} item={result.data}/>}</>;
}

function PlaylistEditor({ base, item }: { base: string; item: PlaylistDetail }) {
  const cache = useQueryClient();
  const navigate = useNavigate();
  const [q, setQ] = useState('');
  const [candidate, setCandidate] = useState('');
  const [snapshotId, setSnapshotId] = useState('');
  const [snapshotOffset, setSnapshotOffset] = useState(0);
  const [changesOffset, setChangesOffset] = useState(0);
  const choices = useData<Page<Track>>('/tracks' + params({ q }), Boolean(q) && item.source !== 'spotify_snapshot');
  const snapshots = useData<Page<Snapshot>>(base + '/snapshots' + params({ offset: snapshotOffset }));
  const snapshot = useData<SnapshotDetail>(base + `/snapshots/${snapshotId}`, Boolean(snapshotId));
  const changes = useData<Page<Change>>(base + '/changes' + params({ offset: changesOffset }));
  const patch = useMutation({
    mutationFn: (body: object) => api(base, { method: 'PATCH', body }),
    onSuccess: () => cache.invalidateQueries(),
  });
  const remove = useMutation({
    mutationFn: () => api(base, { method: 'DELETE' }),
    onSuccess: () => { void cache.invalidateQueries(); navigate('/playlists'); },
  });
  const restore = useMutation({
    mutationFn: (snapshotId: string) => api(base + `/snapshots/${snapshotId}/restore`, { method: 'POST' }),
    onSuccess: () => { setSnapshotId(''); return cache.invalidateQueries(); },
  });
  const append = useMutation({
    mutationFn: (track_id: string) => api(base + '/tracks', { method: 'POST', body: { track_id } }),
    onSuccess: () => cache.invalidateQueries(),
  });
  const save = useMutation({ mutationFn: () => download(base + '/export', 'playlist.json') });
  const isSpotify = item.source === 'spotify_snapshot';
  const importPath = item.source === 'netease' ? '/netease' : isSpotify ? '/sga' : '/import';
  const ids = item.tracks.map((track) => track.id);
  function move(index: number, direction: number) {
    const reordered = [...ids];
    [reordered[index], reordered[index + direction]] = [reordered[index + direction], reordered[index]];
    patch.mutate({ track_ids: reordered });
  }
  function edit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); patch.mutate(Object.fromEntries(new FormData(event.currentTarget)));
  }
  return <>
    <Panel title="管理歌单" action={<div className="actions">
      <Link className="button secondary" to={importPath + params({ playlist: item.id })}>导入新版本</Link>
      {!isSpotify && <Button onClick={() => save.mutate()} disabled={save.isPending}><Download size={16}/> 备份 JSON</Button>}
    </div>}>
      <form className="stack" onSubmit={edit} key={`${item.name}:${item.category}:${item.description}`}>
        <div className="two-grid"><label>歌单名称<input name="name" defaultValue={item.name} maxLength={180} required
          readOnly={isSpotify}/></label><label>分类<input name="category" defaultValue={item.category} maxLength={80}/></label></div>
        <label>描述<textarea name="description" defaultValue={item.description} maxLength={1000} rows={2}/></label>
        <div className="actions"><Button type="submit" tone="primary" disabled={patch.isPending}>保存信息</Button>
          <Button tone="danger" disabled={remove.isPending} onClick={() => { if (window.confirm(`删除歌单「${item.name}」？`)) remove.mutate(); }}>
            <Trash2 size={16}/> 删除歌单</Button></div>
      </form>
      {item.source_url && <p><a className="text-link" href={item.source_url} target="_blank" rel="noreferrer">打开原始歌单</a></p>}
      <ErrorLine error={patch.error || remove.error || save.error}/>
    </Panel>
    <Panel title="曲目" action={<Button onClick={() => patch.mutate({ track_ids: [...new Set(ids)] })}
      disabled={patch.isPending || new Set(ids).size === ids.length}><ListRestart size={16}/> 去重</Button>}>
      {!isSpotify && <div className="filters">
        <label>查找可添加曲目<input value={q} maxLength={200} onChange={(event) => { setQ(event.target.value); setCandidate(''); }}/></label>
        <label>选中曲目<select value={candidate} onChange={(event) => setCandidate(event.target.value)}>
          <option value="">请选择</option>{choices.data?.items.filter((track) => track.source !== 'candidate' || item.source === 'local')
            .map((track) => <option value={track.id} key={track.id}>{track.title} · {track.artist}</option>)}</select></label>
        <Button disabled={!candidate || patch.isPending || append.isPending} onClick={() => {
          append.mutate(candidate); setCandidate('');
        }}><Plus size={16}/> 加入歌单</Button><ErrorLine error={choices.error || append.error}/>
      </div>}
      <TrackList tracks={item.tracks} action={(track, index) => <div className="track-controls">
        <Button className="icon-only" tone="quiet" disabled={index === 0 || patch.isPending}
          aria-label={`上移 ${track.title}`} onClick={() => move(index, -1)}><ArrowUp size={15}/></Button>
        <Button className="icon-only" tone="quiet" disabled={index + 1 === ids.length || patch.isPending}
          aria-label={`下移 ${track.title}`} onClick={() => move(index, 1)}><ArrowDown size={15}/></Button>
        <Button className="icon-only" tone="quiet" disabled={patch.isPending} aria-label={`移除 ${track.title}`}
          onClick={() => patch.mutate({track_ids: ids.filter((_, position) => position !== index)})}><Trash2 size={15}/></Button>
      </div>}/>
    </Panel>
    <div className="two-grid">
      <Panel title="历史版本"><ErrorLine error={snapshots.error || snapshot.error || restore.error}/>
        {snapshots.data?.items.length ? <ul className="simple-list">{snapshots.data.items.map((row) => <li key={row.id}>
          <Button tone="quiet" onClick={() => setSnapshotId(row.id)}>版本 {row.sequence}</Button>
          <small>{row.track_count} 首 · {formatDate(row.created_at)}</small></li>)}</ul> : snapshots.data && <Empty title="暂无版本"/>}
        {snapshots.data && <Pager offset={snapshotOffset} limit={20} total={snapshots.data.total}
          move={(direction) => setSnapshotOffset(snapshotOffset + direction)}/>}
        {snapshotId && snapshot.data && <section className="version"><h3>{snapshot.data.state.name}</h3><ol>
          {snapshot.data.state.tracks.map((track, index) => <li key={`${track.id}:${index}`}>{track.title} · {track.artist}</li>)}</ol>
          <Button onClick={() => { if (window.confirm('恢复到此版本并记录为一次新变更？')) restore.mutate(snapshotId); }}
            disabled={restore.isPending}>恢复此版本</Button></section>}
      </Panel>
      <Panel title="变更记录"><ErrorLine error={changes.error}/>{changes.isPending && <Loading/>}
        {changes.data?.items.length ? <ChangeList values={changes.data.items}/> : changes.data && <Empty title="暂无变更"/>}
        {changes.data && <Pager offset={changesOffset} limit={20} total={changes.data.total}
          move={(direction) => setChangesOffset(changesOffset + direction)}/>}
      </Panel>
    </div></>;
}

function ChangeList({ values }: { values: Change[] }) {
  return <ul className="change-list">{values.map((change) => <li key={change.id}><details>
    <summary>{change.playlist} · {formatDate(change.created_at)}</summary>
    <p className="muted">新增 {change.added.length} · 移除 {change.removed.length} · 变序 {change.moved.length}
      {change.metadata.length ? ' · 歌单信息修改' : ''}</p>
    {([['新增', change.added], ['移除', change.removed], ['变序', change.moved]] as const).map(([label, tracks]) =>
      tracks.length > 0 && <ul key={label}>{tracks.map((track, index) =>
        <li key={`${track.id}:${index}`}>{label} · {track.title} · {track.artist}</li>)}</ul>)}
    <Link className="text-link" to={`/playlists/${change.playlist_id}`}>打开歌单</Link>
  </details></li>)}</ul>;
}

export function Notifications() {
  const [offset, setOffset] = useState(0);
  const result = useData<Page<Change>>('/notifications' + params({ offset }));
  return <><Header title="通知" description="查看歌单新增、移除、排序和信息变化。"/>
    <Panel><ErrorLine error={result.error}/>{result.isPending && <Loading/>}
      {result.data?.items.length ? <ChangeList values={result.data.items}/> : result.data && <Empty title="暂无通知"/>}
      {result.data && <Pager offset={offset} limit={20} total={result.data.total} move={(direction) => setOffset(offset + direction)}/>}
    </Panel></>;
}
