import { afterEach, expect, test, vi } from 'vitest';
import { captureNeteaseTable, neteaseBookmarklet } from './neteaseCapture';

afterEach(() => vi.restoreAllMocks());

test('the bookmarklet copies all 50 displayed rows in order with clean titles', async () => {
  const page = document.implementation.createHTMLDocument();
  page.head.innerHTML = '<base href="https://music.163.com/">';
  const rows = Array.from({ length: 50 }, (_, i) => `<tr><td><span class="num">${i + 1}</span></td>
    <td><a href="/song?id=${i + 101}"><b title="Song ${i + 1}">Song x ${i + 1}</b></a></td>
    <td><span class="u-dur">03:20</span><span>extra text</span></td>
    <td><div title="Mira / Kai">M x ira</div></td>
    <td><a href="/album?id=8" title="Tides">Ti x des</a></td></tr>`).join('');
  page.body.innerHTML = `<h2 class="f-ff2">Example</h2><span id="playlist-track-count">50</span>
    <table>${rows}</table>`;
  vi.spyOn(HTMLTableRowElement.prototype, 'getClientRects').mockReturnValue({ length: 1 } as DOMRectList);
  const root = {
    location: new URL('https://music.163.com/#/playlist?id=123&uct2=not-copied'),
    querySelector: page.querySelector.bind(page), querySelectorAll: page.querySelectorAll.bind(page),
  } as unknown as Document;
  const payload = captureNeteaseTable(root);
  expect(payload.url).toBe('https://music.163.com/playlist?id=123');
  expect(payload.advertised_count).toBe(50);
  expect(payload.tracks).toHaveLength(50);
  expect(payload.tracks.at(-1)).toEqual({ position: 50, external_id: '150', title: 'Song 50',
    artist: 'Mira / Kai', album: 'Tides', duration_ms: 200000 });
  const writeText = vi.fn().mockResolvedValue(undefined);
  const run = new Function('document', 'navigator', 'alert', 'prompt', neteaseBookmarklet().slice(11));
  run(root, { clipboard: { writeText } }, vi.fn(), vi.fn());
  await vi.waitFor(() => expect(writeText).toHaveBeenCalledWith(JSON.stringify(payload)));
});
