import assert from 'node:assert/strict';
import {mkdir, readFile} from 'node:fs/promises';
import {chromium} from 'playwright';

const browser = await chromium.launch({
  executablePath: process.env.STUDIO_CHROMIUM || '/usr/bin/chromium',
  headless: true,
  args: ['--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader'],
});
try {
  const page = await browser.newPage({viewport: {width: 640, height: 360}});
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  const build = new URL('../node_modules/three/build/', import.meta.url);
  const [module, core] = await Promise.all(
    ['three.module.js', 'three.core.js'].map(name => readFile(new URL(name, build), 'utf-8')),
  );
  await page.route('https://studio.invalid/**', route => {
    const path = new URL(route.request().url()).pathname;
    if (path === '/three.module.js' || path === '/three.core.js') {
      return route.fulfill({contentType: 'application/javascript', body: path === '/three.module.js' ? module : core});
    }
    return route.fulfill({contentType: 'text/html', body: '<body style="margin:0;background:#111716"><main></main></body>'});
  });
  await page.goto('https://studio.invalid');
  const metrics = await page.evaluate(async () => {
    const THREE = await import('https://studio.invalid/three.module.js');
    const renderer = new THREE.WebGLRenderer({antialias: true, preserveDrawingBuffer: true});
    renderer.setSize(640, 360);
    const scene = new THREE.Scene();
    scene.background = new THREE.Color('#111716');
    const camera = new THREE.PerspectiveCamera(45, 640 / 360, 0.01, 100);
    camera.position.z = 4;
    const cube = new THREE.Mesh(new THREE.BoxGeometry(), new THREE.MeshNormalMaterial());
    cube.rotation.set(0.65, 0.6, 0.2);
    scene.add(cube);
    renderer.render(scene, camera);
    document.querySelector('main').appendChild(renderer.domElement);
    const gl = renderer.getContext();
    const rgba = new Uint8Array(4);
    gl.readPixels(320, 180, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, rgba);
    const info = gl.getExtension('WEBGL_debug_renderer_info');
    return {revision: THREE.REVISION, renderer: info ? gl.getParameter(info.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER),
      objects: renderer.info.render.calls, center: [...rgba]};
  });
  assert.deepEqual(errors, []);
  assert.equal(metrics.objects, 1);
  assert.ok(metrics.center.some((value, index) => index < 3 && value > 80));
  await mkdir('reports/smoke', {recursive: true});
  await page.screenshot({path: 'reports/smoke/three.png'});
  console.log(JSON.stringify(metrics));
} finally {
  await browser.close();
}
