// Verify that inputs can reuse uploaded and generated media without uploading it again.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const root = path.resolve(__dirname, '../..');
const dist = process.env.MAESTRO_UI_DIST || path.join(root, 'ui/dist');
const esbuild = require(path.join(root, 'ui/node_modules/esbuild'));
const {chromium} = require(process.env.MAESTRO_PLAYWRIGHT || 'playwright');

const PNG = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==', 'base64');

(async () => {
  const bundle = await esbuild.build({
    stdin: {
      resolveDir: path.join(root, 'ui'), loader: 'tsx',
      contents: `
        import React from 'react'; import { createRoot } from 'react-dom/client';
        import { useStore } from './src/stores/useStore';
        import { uploadImage, uploadAudio } from './src/api/client';
        import { InputsPanel } from './src/components/Sidebar/InputsPanel';
        import { OmniReferenceSection } from './src/components/Sidebar/OmniReferenceSection';
        import { ImageRefSection } from './src/components/Sidebar/ImageRefSection';
        import { RetakeControls } from './src/components/Sidebar/RetakeControls';
        import { MultiClipEditor } from './src/components/Sidebar/MultiClipEditor';
        const initial = useStore.getState();
        const components = { frames: InputsPanel, references: OmniReferenceSection, images: ImageRefSection, retake: RetakeControls, clips: MultiClipEditor };
        let renderer;
        window.store = useStore;
        window.uploadImage = uploadImage;
        window.uploadAudio = uploadAudio;
        window.mount = (name, patch) => {
          renderer?.unmount();
          useStore.setState({ ...initial, activeWorkspace: 'default', ...patch, params: { ...initial.params, ...patch.params } });
          renderer = createRoot(document.getElementById('root'));
          renderer.render(React.createElement(components[name]));
        };
      `,
    },
    bundle: true, write: false, logLevel: 'silent', jsx: 'automatic',
    define: {'process.env.NODE_ENV': '"development"'},
  });
  const stylesheet = /href=["']([^"']+\.css(?:\?[^"']*)?)["']/.exec(fs.readFileSync(path.join(dist, 'index.html'), 'utf8'))[1];
  const browser = await chromium.launch({
    headless: true,
    ...(process.platform === 'win32' ? {executablePath: process.env.MAESTRO_CHROME || 'C:/Program Files/Google/Chrome/Application/chrome.exe'} : {}),
  });
  try {
    const page = await browser.newPage({viewport: {width: 420, height: 820}});
    page.setDefaultTimeout(10000);
    const errors = [], uploads = [], listings = [], probes = [];
    let failListing = false;
    page.on('pageerror', error => errors.push(error.message));
    const item = (workspace, name, type, extra = {}) => ({
      id: `${workspace}/${name}`, workspace, name, type, mode: null, size: 10, created_at: 1,
      path: `C:/media/${workspace}/${name}`, url: `/api/v1/file/${name}?workspace=${workspace}`, ...extra,
    });
    const library = [
      item('__uploads__', 'aaaa1111.png', 'image', {original_filename: 'holiday.png'}),
      item('__uploads__', 'bbbb2222.png', 'image'), item('__uploads__', 'cccc3333.mp4', 'video'),
      item('default', 'made image.png', 'image'), item('other', 'made clip.mp4', 'video'),
      item('other', 'loop.gif', 'video'), item('default', 'song.mp3', 'audio'), item('default', 'voice.wav', 'audio'),
    ];
    const types = {images: 'image', videos: 'video', audio: 'audio'};
    await page.route('**/*', async route => {
      const request = route.request(), url = new URL(request.url()), {pathname} = url;
      const json = value => route.fulfill({json: value});
      if (pathname === '/') return route.fulfill({contentType: 'text/html', body: '<meta name="viewport" content="width=device-width,initial-scale=1"><div id="root"></div>'});
      if (pathname === '/api/v1/workspaces') return json({active: 'default', workspaces: [{name: 'default', path: ''}, {name: 'other', path: ''}]});
      if (pathname === '/api/v1/outputs') {
        const query = Object.fromEntries(url.searchParams);
        listings.push(query);
        if (failListing) return route.fulfill({status: 500, json: {}});
        const found = library.filter(entry => entry.type === types[query.media_filter]
          && (query.workspace === '__all__' ? entry.workspace !== '__uploads__' : entry.workspace === query.workspace)
          && `${entry.name} ${entry.original_filename || ''}`.includes(query.search || ''));
        // The uploaded images need two pages.
        if (query.workspace === '__uploads__' && query.media_filter === 'images' && !query.search) {
          return json({outputs: query.cursor ? found.slice(1) : found.slice(0, 1), total: 2, next_cursor: query.cursor ? null : 'next'});
        }
        return json({outputs: found, total: found.length, next_cursor: null});
      }
      if (pathname === '/api/v1/editor/media/probe') {
        const {asset} = request.postDataJSON();
        probes.push(asset);
        return json({name: asset.name, type: 'video', path: asset.path, duration: 4, width: 640, height: 360, fps: 24, has_audio: true});
      }
      if (pathname === '/api/v1/upload' || pathname === '/api/v1/upload-audio') {
        uploads.push(pathname);
        return json({filename: 'converted.wav', path: 'C:/uploads/audio/converted.wav', url: '/api/v1/uploads/audio/converted.wav', duration_seconds: 4});
      }
      if (pathname.startsWith('/api/v1/file/') || pathname.startsWith('/api/v1/thumbnail/')) {
        const name = decodeURIComponent(pathname.split('/').pop());
        return route.fulfill({contentType: pathname.includes('thumbnail') || name.endsWith('png') ? 'image/png' : name.endsWith('mp3') ? 'audio/mpeg' : name.endsWith('wav') ? 'audio/wav' : 'video/mp4', body: PNG});
      }
      return json({});
    });
    await page.goto('http://maestro.test/');
    await page.addStyleTag({content: fs.readFileSync(path.join(dist, stylesheet.replace(/^\/+/, '').split('?')[0]), 'utf8')});
    await page.addScriptTag({content: bundle.outputFiles[0].text});
    const mount = (name, patch) => page.evaluate(args => window.mount(args.name, args.patch), {name, patch});
    const param = key => page.evaluate(key => window.store.getState().params[key], key);
    const dialog = page.getByRole('dialog', {name: 'Choose from library'});
    const open = label => page.getByRole('button', {name: `Browse library for ${label}`, exact: true}).click();
    const source = name => dialog.getByRole('button', {name, exact: true}).click();
    const pick = name => dialog.getByRole('button', {name, exact: true}).click();
    const use = async () => {
      await dialog.getByRole('button', {name: /^Use /}).click();
      await dialog.waitFor({state: 'hidden'});
    };
    const shot = async name => { if (process.env.MAESTRO_SHOTS) await page.screenshot({path: path.join(process.env.MAESTRO_SHOTS, name + '.png')}); };

    // An uploaded start frame: later pages load, and submitting reuses the stored file.
    const framesPatch = {modelOptions: {supports_end_frame: true, audio_prompt_type_sources: {selection: ['A', 'K']}}, params: {audio_guide: undefined, video_guide: undefined}};
    await mount('frames', framesPatch);
    for (const [viewportWidth, gridWidth] of [[1280, 360], [320, 264]]) {
      await page.setViewportSize({width: viewportWidth, height: 820});
      await page.locator('.studio-media-grid').evaluate((grid, width) => { grid.style.width = width + 'px'; }, gridWidth);
      for (const [tileName, label] of [['Start / end frame', 'frame image'], ['Soundtrack', 'soundtrack'], ['Control video', 'control video']]) {
        const upload = page.getByRole('button', {name: tileName, exact: true});
        const tile = await upload.boundingBox(), icon = await upload.locator('svg').boundingBox();
        const button = await page.getByRole('button', {name: `Browse library for ${label}`, exact: true}).boundingBox();
        assert.ok(button.x >= tile.x && button.x + button.width <= tile.x + tile.width, `${tileName} keeps the library button inside its tile.`);
        assert.ok(button.y + button.height <= icon.y || button.x >= icon.x + icon.width, `${tileName} keeps its icon clear of the library button.`);
      }
      await shot('frames-' + gridWidth);
    }
    await page.setViewportSize({width: 420, height: 820});
    await open('frame image');
    await dialog.getByRole('button', {name: 'holiday.png', exact: true}).waitFor();
    await dialog.getByRole('button', {name: 'Load more'}).click();
    await pick('bbbb2222.png');
    await shot('dialog-phone');
    await use();
    const reused = await page.evaluate(() => window.uploadImage(window.store.getState().startImage));
    assert.equal(reused.path, 'C:/media/__uploads__/bbbb2222.png');
    assert.deepEqual(uploads, []);

    // A generated video from any folder is passed by path, and GIFs are left out.
    await mount('frames', framesPatch);
    await open('control video');
    await source('Generated');
    await dialog.getByRole('button', {name: 'made clip.mp4', exact: true}).waitFor();
    assert.equal(await dialog.getByRole('button', {name: 'loop.gif', exact: true}).count(), 0);
    assert.equal(listings.at(-1).workspace, '__all__');
    await pick('made clip.mp4');
    await use();
    assert.equal(await param('video_guide'), 'C:/media/other/made clip.mp4');
    assert.equal(probes.at(-1).workspace, 'other');
    assert.deepEqual(uploads, []);

    // Compressed audio is converted by the upload route; WAV is used as it is.
    await mount('frames', framesPatch);
    await open('soundtrack');
    await pick('voice.wav');
    await use();
    assert.equal(await param('audio_guide'), 'C:/media/default/voice.wav');
    assert.deepEqual(uploads, []);
    await mount('frames', framesPatch);
    await open('soundtrack');
    await pick('song.mp3');
    await use();
    assert.equal(await param('audio_guide'), 'C:/uploads/audio/converted.wav');
    assert.deepEqual(uploads.splice(0), ['/api/v1/upload-audio']);

    // Mixed references accept every type, and double-click uses a file directly.
    await mount('references', {modelOptions: {omni_reference: true}, params: {minimax_h3_references: []}});
    await open('reference');
    await source('Uploaded');
    await dialog.getByRole('button', {name: 'holiday.png', exact: true}).dblclick();
    await dialog.waitFor({state: 'hidden'});
    await page.getByRole('button', {name: 'Browse library for reference', exact: true}).waitFor();
    await open('reference');
    await source('Videos');
    await pick('cccc3333.mp4');
    await use();
    assert.deepEqual((await param('minimax_h3_references')).map(ref => [ref.type, ref.path, ref.has_audio]),
      [['image', 'C:/media/__uploads__/aaaa1111.png', false], ['video', 'C:/media/__uploads__/cccc3333.mp4', true]]);
    assert.deepEqual(uploads, []);
    await shot('references');

    // Several reference images at once, search, errors and Escape.
    await mount('images', {generationMode: 'image', imageRefs: [], modelOptions: {image_ref_choices: {choices: [['Refs', 'I']], visible: true}}, params: {}});
    await open('reference images');
    await pick('holiday.png');
    await dialog.getByRole('searchbox').fill('bbbb');
    await pick('bbbb2222.png');
    await dialog.getByRole('button', {name: 'Use 2 files'}).waitFor();
    await use();
    assert.deepEqual(await page.evaluate(() => window.store.getState().imageRefs.map(file => file.name)), ['aaaa1111.png', 'bbbb2222.png']);
    await open('reference images');
    failListing = true;
    await source('Generated');
    await dialog.getByRole('alert').waitFor();
    failListing = false;
    await dialog.getByRole('button', {name: 'Try again'}).click();
    await dialog.getByRole('button', {name: 'made image.png', exact: true}).waitFor();
    await page.keyboard.press('Escape');
    await dialog.waitFor({state: 'hidden'});
    assert.equal(await page.evaluate(() => document.activeElement.getAttribute('aria-label')), 'Browse library for reference images');

    await mount('retake', {params: {}});
    await open('Retake source video');
    await pick('made clip.mp4');
    await use();
    assert.equal(await page.evaluate(() => window.store.getState().editVideoPath), 'C:/media/other/made clip.mp4');
    assert.deepEqual(uploads, []);

    await mount('clips', {clips: [{prompt: '', startImage: null}, {prompt: '', startImage: null}], params: {}});
    await open('clip 2 start image');
    await source('Uploaded');
    await pick('holiday.png');
    await use();
    assert.deepEqual(await page.evaluate(() => window.store.getState().clips.map(clip => clip.startImage?.name ?? null)), [null, 'aaaa1111.png']);
    assert.deepEqual(uploads, []);
    assert.deepEqual(errors, []);
    console.log('Media library inputs passed.');
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
