export type ImageEditBase = {
  id: string;
  x: number;
  y: number;
  width: number;
  height: number;
};

export type ImageEdit =
  | (ImageEditBase & { kind: "crop" })
  | (ImageEditBase & { kind: "erase"; fill: string })
  | (ImageEditBase & {
      kind: "circle";
      stroke: string;
      strokeWidth: number;
    })
  | (ImageEditBase & {
      kind: "text";
      text: string;
      color: string;
      background: string;
      fontSize: number;
    });

export type ImageTool =
  | "select"
  | "draw"
  | "crop"
  | "erase"
  | "circle"
  | "text";

export function normalizeEditBounds(
  start: { x: number; y: number },
  end: { x: number; y: number },
  imageWidth: number,
  imageHeight: number,
): ImageEditBase {
  const x1 = Math.max(0, Math.min(imageWidth, start.x));
  const y1 = Math.max(0, Math.min(imageHeight, start.y));
  const x2 = Math.max(0, Math.min(imageWidth, end.x));
  const y2 = Math.max(0, Math.min(imageHeight, end.y));
  return {
    id: "",
    x: Math.min(x1, x2),
    y: Math.min(y1, y2),
    width: Math.abs(x2 - x1),
    height: Math.abs(y2 - y1),
  };
}

export function validImageEdit(
  edit: ImageEdit,
  imageWidth: number,
  imageHeight: number,
): boolean {
  const values = [edit.x, edit.y, edit.width, edit.height];
  if (
    !edit.id ||
    !values.every(Number.isFinite) ||
    edit.x < 0 ||
    edit.y < 0 ||
    edit.width < 3 ||
    edit.height < 3 ||
    edit.x + edit.width > imageWidth + 0.01 ||
    edit.y + edit.height > imageHeight + 0.01
  )
    return false;
  if (edit.kind === "crop") return true;
  if (edit.kind === "erase") return /^#[0-9a-f]{6}$/i.test(edit.fill);
  if (edit.kind === "circle")
    return (
      /^#[0-9a-f]{6}$/i.test(edit.stroke) &&
      Number.isFinite(edit.strokeWidth) &&
      edit.strokeWidth >= 1 &&
      edit.strokeWidth <= 100
    );
  return (
    typeof edit.text === "string" &&
    edit.text.length <= 500 &&
    /^#[0-9a-f]{6}$/i.test(edit.color) &&
    /^#[0-9a-f]{8}$/i.test(edit.background) &&
    Number.isFinite(edit.fontSize) &&
    edit.fontSize >= 8 &&
    edit.fontSize <= 300
  );
}

export async function sampleBorderColor(
  image: HTMLImageElement,
  bounds: ImageEditBase,
): Promise<string> {
  const canvas = document.createElement("canvas");
  canvas.width = image.naturalWidth;
  canvas.height = image.naturalHeight;
  const context = canvas.getContext("2d", { willReadFrequently: true });
  if (!context) return "#ffffff";
  context.drawImage(image, 0, 0);
  const x1 = Math.max(0, Math.floor(bounds.x) - 2);
  const y1 = Math.max(0, Math.floor(bounds.y) - 2);
  const x2 = Math.min(image.naturalWidth - 1, Math.ceil(bounds.x + bounds.width) + 2);
  const y2 = Math.min(image.naturalHeight - 1, Math.ceil(bounds.y + bounds.height) + 2);
  const samples: number[][] = [];
  const take = (x: number, y: number) => {
    const pixel = context.getImageData(x, y, 1, 1).data;
    if (pixel[3] > 0) samples.push([pixel[0], pixel[1], pixel[2]]);
  };
  const step = Math.max(1, Math.floor(Math.max(x2 - x1, y2 - y1) / 80));
  for (let x = x1; x <= x2; x += step) {
    take(x, y1);
    take(x, y2);
  }
  for (let y = y1 + step; y < y2; y += step) {
    take(x1, y);
    take(x2, y);
  }
  if (!samples.length) return "#ffffff";
  const median = (channel: number) => {
    const values = samples.map((p) => p[channel]).sort((a, b) => a - b);
    return values[Math.floor(values.length / 2)];
  };
  return `#${[median(0), median(1), median(2)]
    .map((value) => value.toString(16).padStart(2, "0"))
    .join("")}`;
}

function outputMime(path: string, sourceType: string): string {
  const extension = path.split(".").pop()?.toLowerCase();
  if (extension === "jpg" || extension === "jpeg") return "image/jpeg";
  if (extension === "webp") return "image/webp";
  if (extension === "png") return "image/png";
  if (["image/jpeg", "image/png", "image/webp"].includes(sourceType))
    return sourceType;
  throw new Error("Image editing supports PNG, JPEG, and WebP exports.");
}

export async function renderEditedImage(
  source: Blob,
  path: string,
  imageWidth: number,
  imageHeight: number,
  edits: ImageEdit[],
): Promise<Blob> {
  if (!edits.length) return source;
  if (!edits.every((edit) => validImageEdit(edit, imageWidth, imageHeight)))
    throw new Error("An image edit is invalid or outside the image.");
  const bitmap = await createImageBitmap(source);
  const canvas = document.createElement("canvas");
  canvas.width = imageWidth;
  canvas.height = imageHeight;
  const context = canvas.getContext("2d");
  if (!context) throw new Error("This browser cannot render edited images.");
  context.drawImage(bitmap, 0, 0, imageWidth, imageHeight);
  bitmap.close();
  for (const edit of edits) {
    if (edit.kind === "crop") {
      context.fillStyle = "#ffffff";
      context.fillRect(0, 0, imageWidth, edit.y);
      context.fillRect(0, edit.y + edit.height, imageWidth, imageHeight - edit.y - edit.height);
      context.fillRect(0, edit.y, edit.x, edit.height);
      context.fillRect(edit.x + edit.width, edit.y, imageWidth - edit.x - edit.width, edit.height);
    } else if (edit.kind === "erase") {
      context.fillStyle = edit.fill;
      context.fillRect(edit.x, edit.y, edit.width, edit.height);
    } else if (edit.kind === "circle") {
      context.beginPath();
      context.ellipse(
        edit.x + edit.width / 2,
        edit.y + edit.height / 2,
        edit.width / 2,
        edit.height / 2,
        0,
        0,
        Math.PI * 2,
      );
      context.strokeStyle = edit.stroke;
      context.lineWidth = edit.strokeWidth;
      context.stroke();
    } else {
      context.fillStyle = edit.background;
      context.fillRect(edit.x, edit.y, edit.width, edit.height);
      context.save();
      context.beginPath();
      context.rect(edit.x, edit.y, edit.width, edit.height);
      context.clip();
      context.fillStyle = edit.color;
      context.font = `${edit.fontSize}px system-ui, sans-serif`;
      context.textBaseline = "top";
      context.fillText(edit.text, edit.x + 6, edit.y + 5, Math.max(0, edit.width - 12));
      context.restore();
    }
  }
  const mime = outputMime(path, source.type);
  return await new Promise<Blob>((resolve, reject) =>
    canvas.toBlob(
      (blob) => (blob ? resolve(blob) : reject(new Error("Image encoding failed."))),
      mime,
      mime === "image/jpeg" || mime === "image/webp" ? 0.95 : undefined,
    ),
  );
}
