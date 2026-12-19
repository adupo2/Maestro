// Remake trim UX: edges stop at the span limits, the range moves by its middle,
// and the preview shows the first/last selected frame while an edge is dragged.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const {execFileSync} = require('node:child_process');
const root = path.resolve(__dirname, '../..');
const esbuild = require(path.join(root, 'ui/node_modules/esbuild'));
const playwright = require(process.env.MAESTRO_PLAYWRIGHT || path.join(root, 'ui/node_modules/playwright'));

const DURATION = 30;
const MAX_SPAN = 345 / 24;
const MIN_SPAN = 3.75;

(async () => {
  const temporary = fs.mkdtempSync(path.join(os.tmpdir(), 'maestro-remake-trim-'));
  let browser;
  try {
    const videoFile = path.join(temporary, 'source.mp4');
    execFileSync('ffmpeg', ['-v', 'error', '-y', '-f', 'lavfi', '-i', `testsrc2=size=320x180:rate=24:duration=${DURATION}`,
      '-c:v', 'libx264', '-g', '24', '-pix_fmt', 'yuv420p', videoFile], {windowsHide: true});
    const media = fs.readFileSync(videoFile);
    const bundle = await esbuild.build({stdin: {contents: `
      import React from 'react'; import {createRoot} from 'react-dom/client';
      import {VideoTimelineSelector} from './src/components/shared/VideoTimelineSelector';
      import {clampTrimRange} from './src/lib/remakeTrim';
      function App() {
        const [range, setRange] = React.useState({start: 0, end: ${MAX_SPAN}});
        const [playhead, setPlayhead] = React.useState(2);
        const [maxSpan, setMaxSpan] = React.useState(undefined);
        window.setMaxSpan = setMaxSpan;
        const edit = (start, end, mode) => {
          const next = clampTrimRange(start, end, ${DURATION}, mode, maxSpan);
          setRange(next);
          setPlayhead(current => Math.max(next.start, Math.min(next.end - 1 / 24, current)));
        };
        window.state = {range, playhead};
        return <div className="mx-auto max-w-sm p-4"><VideoTimelineSelector videoUrl="/source.mp4" duration={${DURATION}}
          startTime={range.start} endTime={range.end} playheadTime={playhead} onPlayheadChange={setPlayhead}
          onStartChange={start => edit(start, range.end, 'start')} onEndChange={end => edit(range.start, end, 'end')}
          onRangeChange={(start, end) => edit(start, end, 'move')}/></div>;
      }
      createRoot(document.getElementById('root')).render(<App/>);
    `, resolveDir: path.join(root, 'ui'), loader: 'tsx'}, bundle: true, write: false,
      jsx: 'automatic', define: {'process.env.NODE_ENV': '"development"'}, logLevel: 'silent'});
    const assets = path.join(root, 'ui/dist/assets');
    const css = fs.readFileSync(path.join(assets, fs.readdirSync(assets).find(name => name.endsWith('.css'))), 'utf8');
    browser = await playwright.chromium.launch({headless: true,
      args: ['--disable-gpu', '--disable-accelerated-video-decode'],
      ...(process.env.MAESTRO_CHROME || process.platform === 'win32'
        ? {executablePath: process.env.MAESTRO_CHROME || 'C:/Program Files/Google/Chrome/Application/chrome.exe'} : {})});
    const page = await browser.newPage({viewport: {width: 600, height: 800}});
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.route('**/*', async route => {
      const request = route.request(), url = new URL(request.url());
      if (url.pathname.endsWith('.mp4')) {
        const range = request.headers().range?.match(/bytes=(\d+)-(\d*)/);
        if (!range) return route.fulfill({contentType: 'video/mp4', body: media});
        const start = Number(range[1]), end = range[2] ? Number(range[2]) : media.length - 1;
        return route.fulfill({status: 206, contentType: 'video/mp4', body: media.subarray(start, end + 1),
          headers: {'Content-Range': `bytes ${start}-${end}/${media.length}`, 'Accept-Ranges': 'bytes'}});
      }
      return route.fulfill({contentType: 'text/html', body: '<div id="root"></div>'});
    });
    await page.goto('http://maestro.test'); await page.addStyleTag({content: css});
    await page.addScriptTag({content: bundle.outputFiles[0].text});
    await page.waitForFunction(() => document.querySelector('video')?.readyState >= 1);

    const timeline = page.getByLabel('Video trim timeline', {exact: true});
    const track = await timeline.boundingBox();
    const x = time => track.x + track.width * time / DURATION;
    const y = track.y + track.height / 2;
    const state = () => page.evaluate(() => window.state);
    const videoTime = () => page.evaluate(() => document.querySelector('video').currentTime);
    const near = (actual, expected, message, tolerance = 0.15) =>
      assert.ok(Math.abs(actual - expected) <= tolerance, `${message}: ${actual} vs ${expected}`);
    async function press(locator) {
      const box = await locator.boundingBox();
      await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
      await page.mouse.down();
    }
    const settle = () => page.waitForFunction(() => !document.querySelector('video').seeking);

    // End edge: past the 14.375 s span it stops; the start does not follow.
    await press(page.getByRole('slider', {name: 'Trim end', exact: true}));
    await page.mouse.move(x(12), y, {steps: 6}); await settle();
    near(await videoTime(), (await state()).range.end - 1 / 24, 'End drag previews the last selected frame', 0.05);
    await page.mouse.move(x(25), y, {steps: 6}); await page.mouse.up();
    let {range} = await state();
    assert.equal(range.start, 0, 'Start stays put when the end hits the span limit');
    near(range.end, MAX_SPAN, 'End stops at the maximum span', 0.001);

    // Start edge: it previews the first frame and stops at the minimum span.
    await press(page.getByRole('slider', {name: 'Trim start', exact: true}));
    await page.mouse.move(x(6), y, {steps: 6}); await settle();
    near(await videoTime(), (await state()).range.start, 'Start drag previews the first selected frame', 0.05);
    await page.mouse.move(x(20), y, {steps: 6}); await page.mouse.up();
    ({range} = await state());
    near(range.end, MAX_SPAN, 'End stays put while the start moves', 0.001);
    near(range.start, MAX_SPAN - MIN_SPAN, 'Start stops at the minimum span', 0.001);
    // Releasing an edge returns the preview to the edit playhead.
    await page.waitForFunction(() => Math.abs(document.querySelector('video').currentTime - window.state.playhead) < 0.01);

    // Reset a 10 s range, then grab its middle and move it.
    await press(page.getByRole('slider', {name: 'Trim start', exact: true}));
    await page.mouse.move(x(range.end - 10), y, {steps: 6}); await page.mouse.up();
    ({range} = await state());
    const span = range.end - range.start;
    near(span, 10, 'Ten-second test range', 0.15);
    const middle = (range.start + range.end) / 2;
    await page.mouse.move(x(middle), y); await page.mouse.down();
    await page.mouse.move(x(middle + 8), y, {steps: 8}); await settle();
    near(await videoTime(), (await state()).range.start, 'Moving the range previews its first frame', 0.05);
    await page.mouse.up();
    ({range} = await state());
    near(range.end - range.start, span, 'Moving keeps the span', 0.001);
    near(range.start, middle + 8 - span / 2, 'Range follows the pointer');
    // Moving past the video end stops at the end, span intact.
    const moved = (range.start + range.end) / 2;
    await page.mouse.move(x(moved), y); await page.mouse.down();
    await page.mouse.move(x(DURATION - 0.5), y, {steps: 8}); await page.mouse.move(x(DURATION) + 40, y, {steps: 2});
    await page.mouse.up();
    ({range} = await state());
    near(range.end, DURATION, 'Range stops at the end of the video', 0.001);
    near(range.end - range.start, span, 'Span is unchanged at the boundary', 0.001);

    // A click inside the selection (no drag) still places the playhead.
    const before = await state();
    const target = before.range.start + 2;
    await page.mouse.click(x(target), y);
    const after = await state();
    assert.deepEqual(after.range, before.range, 'A click does not move the range');
    near(after.playhead, target, 'A click inside the selection sets the playhead');

    // BFS (multi-pass) spans are not held to one 14.4 s pass.
    await page.evaluate(() => window.setMaxSpan(3600));
    const bfsStart = (await state()).range.start;
    await press(page.getByRole('slider', {name: 'Trim start', exact: true}));
    await page.mouse.move(x(1), y, {steps: 8}); await page.mouse.up();
    ({range} = await state());
    assert.ok(range.end - range.start > 25, `BFS range spans past one pass: ${range.start}-${range.end} (from ${bfsStart})`);
    near(range.end, DURATION, 'End stays put while the BFS start moves', 0.001);

    assert.deepEqual(errors, []);
    console.log('Remake trim: span-limited edges, range move, edge previews, playhead click and long BFS spans passed');
  } finally {
    await browser?.close();
    fs.rmSync(temporary, {recursive: true, force: true});
  }
})().catch(error => {
  console.error(error);
  process.exit(1);
});
