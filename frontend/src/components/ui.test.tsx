import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { Empty, ErrorLine, Pager } from './ui';

afterEach(cleanup);
describe('工作区通用状态', () => {
  it('renders the requested empty state and import link', () => {
    render(<MemoryRouter><Empty title="暂无曲目" to="/import"/></MemoryRouter>);
    expect(screen.getByText('暂无曲目')).toBeTruthy();
    expect(screen.getByRole('link', { name: '开始导入' }).getAttribute('href')).toBe('/import');
  });
  it('exposes API errors and supports page navigation', () => {
    const move = vi.fn();
    render(<><ErrorLine error={new Error('无法保存')}/><Pager offset={0} limit={10} total={17} move={move}/></>);
    expect(screen.getByRole('alert').textContent).toContain('无法保存');
    const previous = screen.getByRole<HTMLButtonElement>('button', { name: '上一页' });
    expect(previous.disabled).toBe(true);
    fireEvent.click(screen.getByRole('button', { name: '下一页' }));
    expect(move).toHaveBeenCalledWith(10);
  });
});
