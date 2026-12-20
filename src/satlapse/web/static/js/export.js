// MP4 in the browser: the server prepares the pictures, the browser's own H.264 encoder
// (WebCodecs) encodes them, and mediabunny (MPL-2.0) puts them in an MP4 file.

import { Output, Mp4OutputFormat, BufferTarget, CanvasSource, QUALITY_HIGH, canEncodeVideo } from '../vendor/mediabunny/mediabunny.min.mjs';
import { t } from './i18n.js';

const FPS = 30;

/** Can this browser make an MP4 of this size? */
export async function canMakeMp4(width, height) {
  if (typeof VideoEncoder === 'undefined') return false;
  try {
    return await canEncodeVideo('avc', { width, height, bitrate: QUALITY_HIGH });
  } catch {
    return false;
  }
}

function loadImage(url) {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.onload = () => resolve(img);
    img.onerror = () => reject(new Error(t('A picture for the video could not be loaded.')));
    img.src = url;
  });
}

/**
 * Encode [{url, ms}] pictures into an MP4 Blob.
 * onProgress(done, total) after each picture; isCancelled() is checked between pictures.
 */
export async function encodeMp4({ pictures, width, height }, onProgress = () => {}, isCancelled = () => false) {
  const canvas = new OffscreenCanvas(width, height);
  const ctx = canvas.getContext('2d', { alpha: false });
  const output = new Output({ format: new Mp4OutputFormat({ fastStart: 'in-memory' }), target: new BufferTarget() });
  const source = new CanvasSource(canvas, { codec: 'avc', bitrate: QUALITY_HIGH, keyFrameInterval: 2 });
  output.addVideoTrack(source, { frameRate: FPS });
  await output.start();

  // Constant 30 frames per second, which every player and sharing app accepts: each picture
  // is repeated for as many video frames as its time covers. Repeats cost almost nothing.
  let ms = 0;
  let frame = 0;
  let next = loadImage(pictures[0].url);
  for (let i = 0; i < pictures.length; i++) {
    if (isCancelled()) {
      await next.catch(() => {}); // Windows cannot delete a picture that is still being read
      await output.cancel();
      return null;
    }
    const img = await next;
    if (i + 1 < pictures.length) next = loadImage(pictures[i + 1].url); // fetch ahead while encoding
    ctx.drawImage(img, 0, 0, width, height);
    ms += pictures[i].ms;
    const until = Math.max(frame + 1, Math.round((ms / 1000) * FPS));
    for (; frame < until; frame++) await source.add(frame / FPS, 1 / FPS);
    onProgress(i + 1, pictures.length);
  }
  source.close();
  await output.finalize();
  return new Blob([output.target.buffer], { type: 'video/mp4' });
}
