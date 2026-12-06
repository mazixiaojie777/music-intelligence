import { useMutation, useQueryClient } from '@tanstack/react-query';
import { FileMusic, Link2, Upload } from 'lucide-react';
import { useState, type FormEvent } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { Button, Empty, ErrorLine, Header, Loading, Pager, Panel } from '../components/ui';
import { useData } from '../hooks/useData';
import { api, ApiError, formatDate, params } from '../services/api';
import { neteaseBookmarklet } from '../services/neteaseCapture';
import { sourceNames, type Page, type Playlist, type ProviderStatus, type Source } from '../types/music';

type RowUnit = 'line' | 'record';
type Issue = { row: number; unit: RowUnit; message: string };
type Preview = { id: string; source: Source; name: string; total: number; valid: number; expires_at: string;
  remote?: { advertised_count: number | null; partial: boolean; mode?: 'browser' } | null;
  issues: Issue[]; row_unit: RowUnit; duplicate_count: number;
  rows: { row: number; title: string; artist: string; album: string | null; already_in_library: boolean;
    duplicate_of: number | null; duplicate_reason: 'external_id' | 'fingerprint' | null }[] };
type ImportResult = { playlist_id: string | null; count: number; created_tracks: number; deduplicated_rows?: number };
type Sync = { id: string; source: Source; action: string; status: string; created_at: string };

function rowLabel(row: number, unit: RowUnit) {
  return `第 ${row} ${unit === 'line' ? '行' : '条'}`;
}

function ImportIssues({ issues, open, remote }: { issues: Issue[]; open?: boolean; remote?: boolean }) {
  if (!issues.length) return null;
  return <details className="details" open={open}><summary>{issues.length} {remote ? '首曲目信息未读到' : '条格式错误'}</summary>
    <ul>{issues.map((issue) => <li key={issue.row}>{rowLabel(issue.row, issue.unit)} · {issue.message}</li>)}</ul>
  </details>;
}

export function ImportPage({ source }: { source: Source }) {
  const cache = useQueryClient();
  const [search] = useSearchParams();
  const selected = search.get('playlist') ?? '';
  const [target, setTarget] = useState(selected);
  const [previewOffset, setPreviewOffset] = useState(0);
  const [historyOffset, setHistoryOffset] = useState(0);
  const [bookmarkStatus, setBookmarkStatus] = useState('');
  const [manualPaste, setManualPaste] = useState(false);
  const playlists = useData<Page<Playlist>>('/playlists' + params({ source, limit: 100 }), source !== 'candidate');
  const history = useData<Page<Sync>>('/providers/sync-history' + params({ limit: 10, offset: historyOffset }));
  const providers = useData<ProviderStatus>('/providers/status', source === 'netease');
  const linkEnabled = providers.data?.netease.link_import_enabled === true;
  const confirm = useMutation({
    mutationFn: ({ item, form }: { item: Preview; form: FormData }) => api<ImportResult>(`/providers/imports/${item.id}/confirm`, {
      method: 'POST', body: { confirmed: true, playlist_id: item.remote?.partial ? null : target || null, deduplicate: form.has('deduplicate'),
        external_ai_permission: form.has('external_ai_permission') },
    }),
    onSuccess: () => cache.invalidateQueries(),
  });
  const preview = useMutation({
    mutationFn: async ({ form, method }: { form: FormData; method: 'link' | 'browser' | 'file' }) => {
      if (method === 'link') return api<Preview>('/providers/netease/link', {method: 'POST', body: form});
      if (method === 'browser') {
        let contents = String(form.get('capture') ?? '').trim();
        if (!contents) {
          try { contents = await navigator.clipboard.readText(); }
          catch {
            setManualPaste(true);
            throw new Error('浏览器未允许读取剪贴板。请将曲目粘贴到下方，再点「预览粘贴的曲目」。');
          }
        }
        if (contents.length > 2097152) throw new Error('读取结果过长，请检查剪贴板中是否是该歌单的曲目。');
        let captured: unknown;
        try { captured = JSON.parse(contents); }
        catch { throw new Error('请先在网易云歌单页点「读取网易云歌单」，再回来预览。'); }
        if (!captured || typeof captured !== 'object' || !('tracks' in captured) || !Array.isArray(captured.tracks) || !captured.tracks.length) {
          throw new Error('剪贴板中没有有效曲目。请在网易云歌单页重新读取。');
        }
        return api<Preview>('/providers/netease/browser-preview', {
          method:'POST', body: {...captured, authorized:form.has('authorized')},
        });
      }
      form.set('source', source);
      return api<Preview>(source === 'netease' ? '/providers/netease/import' : '/providers/imports/preview',
        { method: 'POST', body: form });
    },
    onMutate: () => { confirm.reset(); setPreviewOffset(0); },
  });
  const errorIssues = preview.error instanceof ApiError ? preview.error.details?.issues : undefined;
  const titles: Record<Source, string> = { local: '导入本地音乐', netease: '网易云音乐', candidate: '导入授权候选库',
    spotify_snapshot: 'SGA Heat Check' };
  function handle(event: FormEvent<HTMLFormElement>, action: (form: FormData) => void) {
    event.preventDefault(); action(new FormData(event.currentTarget));
  }
  return <><Header title={titles[source]} description={source === 'spotify_snapshot'
    ? '上传有权处理的歌单文件，对比 SGA Heat Check 的历次快照。'
    : source === 'netease' ? '粘贴网易云歌单链接，预览能导入的公开曲目。' : '从有权使用的 CSV 或 JSON 文件导入曲目。'}/>
    <div className="two-grid">
      {source === 'netease' && <Panel title="从网易云链接导入" note="粘贴链接后即可读取公开曲目。">
        <form className="stack" onSubmit={(event) => handle(event, (form) => preview.mutate({form, method:'link'}))}>
          <label>官方歌单链接<input type="url" name="body" maxLength={1000} required placeholder="https://music.163.com/playlist?id=…"/></label>
          <label className="check"><input name="authorized" type="checkbox" value="true" required/>我确认有权导入这些公开曲目</label>
          {!linkEnabled && <p className="muted">{providers.isPending ? '正在检查可用性' :
            providers.error ? '暂时无法检查链接导入是否可用。' : '自动读取曲目需要网易云许可。当前可上传曲目文件。'}</p>}
          <Button tone="primary" type="submit" disabled={!linkEnabled || preview.isPending || confirm.isPending}><Link2 size={17}/>
            {preview.isPending && preview.variables?.method === 'link' ? '正在读取' : '读取歌单并预览'}</Button>
          {preview.variables?.method === 'link' && <><ErrorLine error={preview.error}/>
            {Array.isArray(errorIssues) && <ImportIssues issues={errorIssues as Issue[]} open remote/>}</>}
        </form>
        {linkEnabled && <details className="details" open><summary>从已登录的网易云页读取完整列表</summary>
          <div className="stack">
            <p className="muted">在已登录的网易云歌单页点收藏夹里的「读取网易云歌单」，再回这里预览。</p>
            <details className="details">
              <summary>首次使用 · 添加读取书签</summary>
              <div className="stack">
                <p className="muted">在 Edge 按 Ctrl + Shift + B 显示收藏夹栏，再把下面的书签拖到栏上。只需设置一次。</p>
                <a className="button secondary drag-bookmark" draggable ref={(link) => {
                  link?.setAttribute('href', neteaseBookmarklet());
                }} onClick={(event) => {
                  event.preventDefault();
                  setBookmarkStatus('请把它拖到浏览器上方的收藏夹栏。');
                }}>读取网易云歌单</a>
                <Button tone="quiet" onClick={async () => {
                  try { await navigator.clipboard.writeText(neteaseBookmarklet()); setBookmarkStatus('已复制。也可以手动新建收藏夹项，将这段内容填入「网址」。'); }
                  catch { setBookmarkStatus('浏览器未允许写入剪贴板。请将书签拖到收藏夹栏。'); }
                }}>手动复制书签网址</Button>
                {bookmarkStatus && <p role="status">{bookmarkStatus}</p>}
              </div>
            </details>
            <form className="stack" onSubmit={(event) => handle(event, (form) => preview.mutate({form, method:'browser'}))}>
              <label className="check"><input name="authorized" type="checkbox" required/>我确认有权导入这些曲目</label>
              {manualPaste && <label>浏览器读取结果<textarea required name="capture" rows={3} maxLength={2097152} placeholder="粘贴书签复制的曲目"/></label>}
              <Button tone="primary" type="submit" disabled={preview.isPending || confirm.isPending}>
                {preview.isPending && preview.variables?.method === 'browser' ? '正在生成预览' : manualPaste ? '预览粘贴的曲目' : '从剪贴板预览'}
              </Button>
              <Button tone="quiet" onClick={() => setManualPaste(!manualPaste)} disabled={preview.isPending || confirm.isPending}>
                {manualPaste ? '改用剪贴板读取' : '手动粘贴曲目'}
              </Button>
              {preview.variables?.method === 'browser' && <ErrorLine error={preview.error}/>}
            </form>
          </div>
        </details>}
      </Panel>}
      <Panel title="上传文件" note="最多 2 MiB 和 2,000 条记录">
        <form className="stack" onSubmit={(event) => handle(event, (form) => preview.mutate({form, method:'file'}))}>
          <label>选择 CSV 或 JSON<input aria-label="选择 CSV 或 JSON" type="file" name="file" accept=".csv,.json" required/></label>
          {source !== 'spotify_snapshot' && source !== 'candidate' &&
            <label>歌单名称<input name="name" maxLength={180} placeholder="可从文件识别"/></label>}
          {source === 'netease' && <label>网易云歌单链接<input name="source_url" type="url" maxLength={1000} placeholder="可选"/></label>}
          <label className="check"><input type="checkbox" required/>我确认有权导入这些数据</label>
          {preview.variables?.method === 'file' && <><ErrorLine error={preview.error}/>
            {Array.isArray(errorIssues) && <ImportIssues issues={errorIssues as Issue[]} open/>}</>}
          <Button tone={source === 'netease' ? 'secondary' : 'primary'} type="submit" disabled={preview.isPending || confirm.isPending}><Upload size={17}/>
            {preview.isPending && preview.variables?.method === 'file' ? '正在处理' : '生成预览'}</Button>
        </form>
      </Panel>
      {source !== 'netease' && <Panel title="文件格式" action={<FileMusic size={19}/>}>
        <p className="muted">使用 title 和 artist 两个必填字段。可添加 album、genres、tags、isrc、release_date 和带时区的 played_at。</p>
        <code>title,artist,album,genres,tags</code>
      </Panel>}
    </div>
    {preview.data && <Panel title="导入预览" note={`${preview.data.name} · ${preview.data.valid}/${preview.data.total} 条有效 · 重复 ${preview.data.duplicate_count} 条 · ${formatDate(preview.data.expires_at)} 到期`}>
      {preview.data.remote && <p className="muted">
        已读取 {preview.data.valid} 首{preview.data.remote.mode === 'browser' ? '浏览器曲目' : '公开曲目'}。{preview.data.remote.advertised_count !== null &&
          `网易云页面标注 ${preview.data.remote.advertised_count} 首。`}
        {preview.data.remote.partial && '本次读取不完整，确认后将另存为新歌单。'}
      </p>}
      <ImportIssues issues={preview.data.issues} remote={Boolean(preview.data.remote)}/>
      <ul className="simple-list">{preview.data.rows.slice(previewOffset, previewOffset + 20).map((row) =>
        <li key={row.row}><span>{rowLabel(row.row, preview.data.row_unit)} · {row.title} · {row.artist}{row.album && ` · ${row.album}`}</span>
          <small>{row.duplicate_of !== null
            ? `与${rowLabel(row.duplicate_of, preview.data.row_unit)}重复（${row.duplicate_reason === 'external_id' ? '按来源歌曲 ID 匹配' : '按曲目指纹匹配'}）`
            : row.already_in_library ? '资料库已存在' : '新曲目'}</small></li>)}</ul>
      <Pager offset={previewOffset} limit={20} total={preview.data.rows.length} move={(direction) => setPreviewOffset(previewOffset + direction)}/>
      {confirm.data ? <p className="success" role="status">已导入 {confirm.data.count} 首，新增 {confirm.data.created_tracks} 首。
        {Boolean(confirm.data.deduplicated_rows) && <> 已合并 {confirm.data.deduplicated_rows} 条重复记录。</>}
        {confirm.data.playlist_id && <> <Link className="text-link" to={`/playlists/${confirm.data.playlist_id}`}>查看歌单</Link></>}</p>
        : <form key={preview.data.id} className="stack" onSubmit={(event) => handle(event, (form) => confirm.mutate({ item: preview.data, form }))}>
          {source !== 'candidate' && source !== 'spotify_snapshot' && !preview.data.remote?.partial && <label>目标歌单<select value={target}
            onChange={(event) => setTarget(event.target.value)}><option value="">新建歌单或按来源链接识别</option>
            {playlists.data?.items.map((playlist) => <option key={playlist.id} value={playlist.id}>{playlist.name}</option>)}</select>
          </label>}
          {target && !preview.data.remote?.partial && <p className="muted">确认后会用本次曲目更新目标歌单，并保留原有版本。</p>}
          <label className="check"><input name="deduplicate" type="checkbox" defaultChecked={source !== 'spotify_snapshot' && !preview.data.remote}/>合并重复曲目</label>
          {source === 'candidate' && <label className="check"><input name="external_ai_permission" type="checkbox"/>
            我确认有权将这些候选元数据提供给配置的模型</label>}
          <ErrorLine error={confirm.error || playlists.error}/>
          <Button tone="primary" type="submit" disabled={confirm.isPending}>确认并保存</Button>
        </form>}
    </Panel>}
    <Panel title="同步与导入记录">
      {history.isPending && <Loading/>}<ErrorLine error={history.error}/>
      {history.data?.items.length ? <ul className="simple-list">{history.data.items.map((item) => <li key={item.id}>
        <span>{sourceNames[item.source]} · {item.action === 'link_import' ? '歌单链接导入' : '文件导入'}</span>
        <small>{item.status === 'completed' ? '已完成' : '失败'} · {formatDate(item.created_at)}</small></li>)}</ul>
        : history.data && <Empty title="暂无记录"/>}
      {history.data && <Pager offset={historyOffset} limit={10} total={history.data.total} move={(direction) => setHistoryOffset(historyOffset + direction)}/>}
    </Panel>
  </>;
}
