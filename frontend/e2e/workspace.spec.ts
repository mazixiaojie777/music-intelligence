import { expect, test } from '@playwright/test';

test('注册、文件导入、分析、歌单和报告', async ({page}) => {
  const email = `browser-${Date.now()}@example.com`;
  const password = 'browser test passphrase 2026';
  await page.goto('/register');
  await page.getByLabel('显示名称').fill('音乐测试');
  await page.getByLabel('电子邮件').fill(email);
  await page.getByLabel('密码').fill(password);
  await page.getByRole('button', {name: '注册'}).click();
  await expect(page.getByRole('heading', {name:'音乐总览'})).toBeVisible();
  await expect(page.getByText('播放事件', {exact:true})).toHaveCount(0);
  await page.getByRole('link', {name:'导入音乐', exact:true}).click();
  await page.getByLabel('选择 CSV 或 JSON').setInputFiles({
    name: 'invalid.json', mimeType: 'application/json', buffer: Buffer.from('[{"title":"Missing"}]'),
  });
  await page.getByLabel('我确认有权导入这些数据').check();
  await page.getByRole('button', {name:'生成预览'}).click();
  await expect(page.getByText('文件中没有有效的曲目')).toBeVisible();
  await expect(page.getByText('第 1 条 · artist 缺少必填值')).toBeVisible();
  await expect(page.getByRole('button', {name:'确认并保存'})).toHaveCount(0);
  await page.getByLabel('选择 CSV 或 JSON').setInputFiles({
    name: 'workspace.csv', mimeType: 'text/csv',
    buffer: Buffer.from('title,artist,album,genres,played_at\nOcean,Mira,Tides,Ambient|Electronic,2025-11-01T20:00:00+08:00\nMissing,,Tides,,\nBlue,Mira,Tides,Electronic,\nOcean,Mira,Tides,Ambient|Electronic,'),
  });
  await page.getByLabel('歌单名称').fill('海边收藏');
  await page.getByRole('button', {name:'生成预览'}).click();
  await expect(page.getByRole('heading', {name:'导入预览'})).toBeVisible();
  await expect(page.getByText('第 2 行 · Ocean · Mira')).toBeVisible();
  await page.getByText('1 条格式错误').click();
  await expect(page.getByText('第 3 行 · artist 缺少必填值')).toBeVisible();
  await expect(page.getByText('与第 2 行重复（按曲目指纹匹配）')).toBeVisible();
  await page.getByRole('button', {name:'确认并保存'}).click();
  await expect(page.getByText(/已导入 2 首，新增 2 首/)).toBeVisible();
  await expect(page.getByText(/已合并 1 条重复记录/)).toBeVisible();
  await page.getByRole('link', {name:'查看歌单', exact:true}).click();
  await expect(page.getByRole('heading', {name:'海边收藏'})).toBeVisible();
  await page.getByRole('button', {name:'下移 Ocean'}).click();
  await page.locator('.change-list summary').first().click();
  await expect(page.getByText(/变序 2/)).toBeVisible();
  await page.getByRole('link', {name:'音乐分析', exact:true}).click();
  await expect(page.getByRole('img', {name:'收藏时间序列'})).toBeVisible();
  await expect(page.getByText(/播放事件|播放活动热力图|播放艺人|播放曲目|播放专辑/)).toHaveCount(0);
  await expect(page.getByRole('img', {name:'收藏流派的共现关系'}).locator('svg').first()).toBeVisible();
  await page.getByRole('link', {name:'AI 音乐分析师', exact:true}).click();
  await page.getByRole('button', {name:'查看本地音乐画像'}).click();
  await expect(page.getByText(/你收藏了 2 首歌/)).toBeVisible();
  await page.getByRole('button', {name:'生成报告'}).click();
  await expect(page.getByText('## 实际数据', {exact:false})).toBeVisible();
  const downloaded = page.waitForEvent('download');
  await page.getByRole('button', {name:'Markdown'}).click();
  expect((await downloaded).suggestedFilename()).toBe('music-report.md');
  await page.getByRole('button', {name:'退出登录'}).click();
  await expect(page.getByRole('heading', {name:'欢迎回来'})).toBeVisible();
  await page.getByLabel('电子邮件').fill(email);
  await page.getByLabel('密码').fill(password);
  await page.getByRole('button', {name:'登录', exact:true}).click();
  await expect(page.getByRole('heading', {name:'音乐总览'})).toBeVisible();
  await expect(page.getByText('Mira', {exact:true})).toBeVisible();
  if (process.env.MI_CAPTURE) await page.screenshot({path: process.env.MI_CAPTURE, fullPage:true});
  await page.setViewportSize({width:390,height:844});
  await page.getByRole('button', {name:'打开导航'}).click();
  await page.getByRole('link', {name:'音乐资料库', exact:true}).click();
  await expect(page.getByRole('heading', {name:'音乐资料库'})).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
});

test('停用旧功能后仍可导入和反馈推荐', async ({page}) => {
  await page.goto('/register');
  await page.getByLabel('显示名称').fill('匹配测试');
  await page.getByLabel('电子邮件').fill(`matches-${Date.now()}@example.com`);
  await page.getByLabel('密码').fill('browser test passphrase 2026');
  await page.getByRole('button', {name:'注册'}).click();
  await expect(page.getByRole('heading', {name:'音乐总览'})).toBeVisible();
  await expect(page.getByRole('link', {name:'Apple Music', exact:true})).toHaveCount(0);
  await expect(page.getByRole('link', {name:'歌曲匹配', exact:true})).toHaveCount(0);
  for (const retired of ['/apple', '/matches']) {
    await page.goto(retired);
    await expect(page.getByRole('heading', {name:'页面不存在'})).toBeVisible();
  }
  async function importFile(path: string, content: string, count = 1) {
    await page.goto(path);
    if (path === '/netease') {
      await expect(page.getByRole('heading', {name:'从网易云链接导入'})).toBeVisible();
      await expect(page.getByText('自动读取曲目需要网易云许可。当前可上传曲目文件。')).toBeVisible();
      await expect(page.getByRole('button', {name:'读取歌单并预览'})).toBeDisabled();
    }
    await page.getByLabel('选择 CSV 或 JSON').setInputFiles({
      name:'tracks.csv', mimeType:'text/csv', buffer:Buffer.from(content),
    });
    await page.getByLabel('我确认有权导入这些数据').check();
    await page.getByRole('button', {name:'生成预览'}).click();
    await page.getByRole('button', {name:'确认并保存'}).click();
    await expect(page.getByRole('status').filter({hasText:`已导入 ${count} 首`})).toBeVisible();
  }
  const collection = 'title,artist,album,genres,isrc\nRain,Mira,Tides,Ambient,USABC2500001';
  await importFile('/netease', collection + '\nRain (Live),Mira,Tides,Ambient,USABC2500001', 2);
  await importFile('/import', collection);
  await page.goto('/music');
  await page.getByRole('combobox', {name:'来源', exact:true}).selectOption('local');
  await expect(page.getByText('Rain', {exact:true})).toBeVisible();
  await expect(page.getByRole('link', {name:'匹配 Rain'})).toHaveCount(0);
  await importFile('/import', 'title,artist\nRain,Mira');
  await page.goto('/music');
  await page.getByRole('combobox', {name:'来源', exact:true}).selectOption('local');
  await page.locator('.track-list li').filter({hasText:'Tides'}).getByRole('button', {name:'检查重复 Rain'}).click();
  const cleanup = page.getByRole('dialog', {name:'清理重复歌曲'});
  await expect(cleanup.getByText(/专辑未填写/)).toBeVisible();
  page.once('dialog', (dialog) => dialog.accept());
  await cleanup.getByRole('button', {name:'删除这条重复记录'}).click();
  await expect(page.getByRole('status').filter({hasText:'已删除 1 条重复记录'})).toBeVisible();
  await expect(page.locator('.track-list li')).toHaveCount(1);
  await importFile('/import', 'title,artist,duration_ms\nRain,Mira,180000\nRain,Mira,181000', 2);
  await page.goto('/music');
  await page.getByRole('combobox', {name:'来源', exact:true}).selectOption('local');
  await page.getByRole('button', {name:'一键清理重复'}).click();
  const bulk = page.getByRole('dialog', {name:'一键清理重复'});
  await expect(bulk.getByText('保留 Rain · Mira')).toBeVisible();
  await expect(bulk.getByText(/本地文件 · Tides/)).toBeVisible();
  await bulk.getByRole('button', {name:'确认删除 2 条重复记录'}).click();
  await expect(page.getByRole('status').filter({hasText:'已删除 2 条重复记录'})).toBeVisible();
  await expect(page.locator('.track-list li')).toHaveCount(1);
  await importFile('/candidates', 'title,artist,album,genres\nDawn,Mira,Currents,Ambient');
  await page.goto('/discovery');
  await expect(page.getByText(/同一收藏艺术家/)).toBeVisible();
  await page.getByRole('button', {name:'不感兴趣'}).click();
  await expect(page.getByText('当前筛选下暂无相似作品')).toBeVisible();
});
