import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, expect, test, vi } from 'vitest';
import { useData } from '../hooks/useData';
import { api } from '../services/api';
import { ImportPage } from './Import';

vi.mock('../hooks/useData', () => ({ useData: vi.fn() }));
vi.mock('../services/api', async (importOriginal) => ({
  ...await importOriginal<typeof import('../services/api')>(), api: vi.fn(),
}));

const capture = {
  url: 'https://music.163.com/playlist?id=123', name: '测试歌单', advertised_count: 1,
  tracks: [{ position: 1, title: '测试歌曲', artist: '测试歌手', external_id: '101' }],
};

function renderImport(readText: () => Promise<string>) {
  vi.stubGlobal('navigator', { clipboard: { readText } });
  vi.mocked(useData).mockImplementation((path) => ({
    data: path === '/providers/status' ? { netease: { link_import_enabled: true } } : { items: [], total: 0 },
  }) as ReturnType<typeof useData>);
  vi.mocked(api).mockResolvedValue({
    id: 'test-preview', name: capture.name, total: 1, valid: 1, duplicate_count: 0,
    row_unit: 'record', rows: [], issues: [], expires_at: '2026-12-05T01:00:00Z',
    remote: { mode: 'browser', advertised_count: 1, partial: false },
  });
  render(<MemoryRouter><QueryClientProvider client={new QueryClient()}>
    <ImportPage source="netease"/>
  </QueryClientProvider></MemoryRouter>);
  fireEvent.click(screen.getByLabelText('我确认有权导入这些曲目'));
}

afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.resetAllMocks(); });

test('previews the clipboard capture without saving the playlist', async () => {
  renderImport(vi.fn().mockResolvedValue(JSON.stringify(capture)));
  const bookmark = screen.getByText('读取网易云歌单');
  expect(bookmark.getAttribute('href')).toMatch(/^javascript:void/);
  expect(bookmark.draggable).toBe(true);
  fireEvent.click(screen.getByRole('button', { name: '从剪贴板预览' }));
  expect(await screen.findByText(/网易云页面标注 1 首/)).toBeTruthy();
  expect(screen.getByRole('button', { name: '确认并保存' })).toBeTruthy();
  expect(api).toHaveBeenCalledExactlyOnceWith('/providers/netease/browser-preview', {
    method: 'POST', body: { ...capture, authorized: true },
  });
});

test('offers manual paste when clipboard permission is denied', async () => {
  renderImport(vi.fn().mockRejectedValue(new DOMException('Denied', 'NotAllowedError')));
  fireEvent.click(screen.getByRole('button', { name: '从剪贴板预览' }));
  expect((await screen.findByRole('alert')).textContent).toContain('浏览器未允许读取剪贴板');
  expect(api).not.toHaveBeenCalled();
  fireEvent.change(screen.getByLabelText('浏览器读取结果'), { target: { value: JSON.stringify(capture) } });
  fireEvent.click(screen.getByRole('button', { name: '预览粘贴的曲目' }));
  expect(await screen.findByRole('heading', { name: '导入预览' })).toBeTruthy();
});
