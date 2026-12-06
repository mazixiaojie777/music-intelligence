export function captureNeteaseTable(root: Document) {
  const neteaseOrigin = 'https://music.163.com';
  const current = new URL(root.location.href);
  const route = current.hash.startsWith('#/') ? new URL(current.hash.slice(1), current.origin) : current;
  const id = route.searchParams.get('id');
  if (current.origin !== neteaseOrigin || route.pathname !== '/playlist' || !id || !/^[1-9][0-9]{0,19}$/.test(id)) {
    throw new Error('请先打开网易云歌单网页。');
  }
  const frame = root.querySelector<HTMLIFrameElement>('#g_iframe')?.contentDocument;
  const tablePage = frame?.location.pathname === '/playlist' && new URL(frame.location.href).searchParams.get('id') === id
    ? frame : root;
  const rows = [...tablePage.querySelectorAll<HTMLTableRowElement>('table tr')];
  const tracks = rows.flatMap((row) => {
    const song = row.querySelector<HTMLAnchorElement>('a[href^="/song?id="]');
    if (!song || !row.getClientRects().length) return [];
    const durationCell = row.cells[2];
    const duration = (durationCell?.querySelector('.u-dur')?.textContent || durationCell?.textContent)
      ?.trim().match(/^(\d+):([0-5]\d)$/);
    const position = Number(row.cells[0]?.querySelector('.num')?.textContent?.trim());
    const title = song.querySelector<HTMLElement>('[title]')?.title || song.title || song.innerText;
    const artistCell = row.cells[3];
    const artist = artistCell?.querySelector<HTMLElement>('[title]')?.title || artistCell?.innerText;
    const album = row.cells[4]?.querySelector<HTMLAnchorElement>('a[href^="/album?id="]');
    if (!title?.trim() || !artist?.trim() || !Number.isInteger(position) || position < 1) return [];
    return [{
      position, title: title.trim(), artist: artist.trim(),
      album: (album?.title || album?.innerText)?.trim() || null,
      duration_ms: duration ? (Number(duration[1]) * 60 + Number(duration[2])) * 1000 : null,
      external_id: new URL(song.href).searchParams.get('id'),
    }];
  });
  if (!tracks.length) throw new Error('还没看到歌曲列表。请等网易云页面加载完成，再点收藏夹里的读取书签。');
  const count = Number(tablePage.querySelector('#playlist-track-count')?.textContent?.trim());
  return {
    url: `${neteaseOrigin}/playlist?id=${id}`,
    name: (tablePage.querySelector('h2.f-ff2')?.textContent ||
      tablePage.querySelector<HTMLMetaElement>('meta[property="og:title"]')?.content || `网易云歌单 ${id}`).trim().slice(0, 180),
    advertised_count: Number.isInteger(count) && count > 0 ? count : null,
    tracks,
  };
}

export function neteaseBookmarklet() {
  return `javascript:void(async()=>{try{const captured=(${captureNeteaseTable.toString()})(document);const text=JSON.stringify(captured);try{await navigator.clipboard.writeText(text);alert('已复制 '+captured.tracks.length+' 首曲目。返回 MUSIC INTELLIGENCE 点「从剪贴板预览」。')}catch{prompt('请复制下面的内容，再回 MUSIC INTELLIGENCE 点「从剪贴板预览」。',text)}}catch(error){alert(error.message)}})()`;
}
