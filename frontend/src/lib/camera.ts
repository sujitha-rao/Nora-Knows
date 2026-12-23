/** Camera helpers. Photos stay in memory and go only to Nora's own server. */

const MAX_SIDE = 2000; // pixels; keeps small print legible and uploads quick
const FRAMES = 4; // stills to choose from

/** Higher means more edges, so sharper text. */
export function sharpness(pixels: Uint8ClampedArray, width: number): number {
  let total = 0;
  for (let i = 0; i + 4 < pixels.length; i += 4) {
    // The last pixel in a row has no neighbour to its right.
    if ((i / 4) % width === width - 1) continue;
    // Green carries most of the brightness, so comparing it alone is enough.
    const step = pixels[i + 1]! - pixels[i + 5]!;
    total += step * step;
  }
  return total / (pixels.length / 4);
}

/** Copy a picture onto a canvas, no larger than `maxSide`. */
function draw(source: CanvasImageSource, width: number, height: number, maxSide: number) {
  const scale = Math.min(1, maxSide / Math.max(width, height));
  const canvas = document.createElement("canvas");
  canvas.width = Math.round(width * scale);
  canvas.height = Math.round(height * scale);
  const context = canvas.getContext("2d", { willReadFrequently: true })!;
  context.drawImage(source, 0, 0, canvas.width, canvas.height);
  return { canvas, context };
}

/** Encode a canvas as a JPEG file. */
const toJpeg = (canvas: HTMLCanvasElement) =>
  new Promise<Blob>((resolve, reject) =>
    canvas.toBlob((b) => (b ? resolve(b) : reject(new Error("No photo"))), "image/jpeg", 0.9),
  );

/** Take a few frames and keep the sharpest, since hands move. */
export async function takePhoto(video: HTMLVideoElement): Promise<Blob> {
  if (!video.videoWidth) throw new Error("The camera isn't ready yet.");
  let best: { canvas: HTMLCanvasElement; score: number } | undefined;
  for (let i = 0; i < FRAMES; i++) {
    const { canvas, context } = draw(video, video.videoWidth, video.videoHeight, MAX_SIDE);
    const score = sharpness(context.getImageData(0, 0, canvas.width, canvas.height).data, canvas.width);
    if (!best || score > best.score) best = { canvas, score };
    await new Promise((r) => setTimeout(r, 120));
  }
  return toJpeg(best!.canvas);
}

/** Shrink an uploaded photo before sending it. */
export async function shrink(file: Blob): Promise<Blob> {
  const image = await createImageBitmap(file, { imageOrientation: "from-image" });
  const { canvas } = draw(image, image.width, image.height, MAX_SIDE);
  image.close();
  return toJpeg(canvas);
}

/** Ask for the camera, preferring the back one on phones. */
export const openCamera = () =>
  navigator.mediaDevices.getUserMedia({
    video: { facingMode: { ideal: "environment" }, width: { ideal: 1920 }, height: { ideal: 1080 } },
  });
